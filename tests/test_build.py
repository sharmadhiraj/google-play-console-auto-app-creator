import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from app_publishing.core import keystore
from app_publishing.play import build as play_build
from app_publishing.play import metadata as play_metadata
from app_publishing.core.project import find_flutter_project
from tests.test_gradle import CANONICAL_GROOVY


def sign_zip(tmp, alias="app", password="pass12345"):
    key = Path(tmp) / f"{alias}.jks"
    keystore.generate_keystore(key, alias, password, "CN=Test, C=NP", 2048, 100)
    zip_path = Path(tmp) / f"{alias}.aab"
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr("base/manifest/AndroidManifest.xml", "x")
    subprocess.run(
        ["jarsigner", "-keystore", str(key), "-storepass", password, str(zip_path), alias],
        check=True, capture_output=True,
    )
    return zip_path, keystore.read_fingerprints(key, password)


class VerifyAabTest(unittest.TestCase):
    def test_matching_signature_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            aab, fingerprints = sign_zip(tmp)
            self.assertEqual(play_build.verify_aab(aab, fingerprints.sha1), fingerprints.sha1)

    def test_wrong_key_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            aab, _ = sign_zip(tmp, alias="one")
            other_dir = Path(tmp) / "other"
            other_dir.mkdir()
            _, other = sign_zip(other_dir, alias="two")
            with self.assertRaises(play_build.BuildError):
                play_build.verify_aab(aab, other.sha1)

    def test_unsigned_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            unsigned = Path(tmp) / "x.aab"
            with zipfile.ZipFile(unsigned, "w") as z:
                z.writestr("a", "b")
            with self.assertRaises(play_build.BuildError):
                play_build.verify_aab(unsigned, "AA:BB")


class JdkTest(unittest.TestCase):
    def test_version_parsing(self):
        for output, expected in (('openjdk version "17.0.10" 2024', 17), ('java version "1.8.0_311"', 8), ('openjdk version "21" 2023', 21)):
            with mock.patch("subprocess.run") as run, mock.patch("pathlib.Path.exists", return_value=True):
                run.return_value = mock.Mock(stderr=output, stdout="")
                self.assertEqual(play_build.jdk_major_version("/jdk"), expected)

    def test_prefers_current_java_home_when_new_enough(self):
        with mock.patch.object(play_build, "jdk_major_version", return_value=21):
            self.assertEqual(play_build.find_jdk_home({"JAVA_HOME": "/j21"}), "/j21")

    def test_falls_back_when_java_home_is_old(self):
        with mock.patch.object(play_build, "jdk_major_version", side_effect=[11, 17]), \
                mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout="/j17\n")):
            self.assertEqual(play_build.find_jdk_home({"JAVA_HOME": "/j11"}), "/j17")

    def test_none_when_nothing_suitable(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stdout="")):
            self.assertIsNone(play_build.find_jdk_home({}))


class GatesTest(unittest.TestCase):
    def test_all_gates_reported_for_empty_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pubspec.yaml").write_text("name: demo\n")
            (root / "android/app").mkdir(parents=True)
            (root / "android/app/build.gradle").write_text(CANONICAL_GROOVY.replace("signingConfig signingConfigs.release", ""))
            project = find_flutter_project(root)
            with mock.patch.object(play_metadata, "require_approved", side_effect=ValueError("Metadata is not approved (state: draft)")):
                errors, _ = play_build.check_gates(project)
            joined = "\n".join(errors)
            self.assertIn("key.jks missing", joined)
            self.assertIn("keystore.properties missing", joined)
            self.assertIn("does not sign release builds", joined)
            self.assertIn("preflight: android/play_store_icon.png: missing", joined)
            self.assertIn("metadata: Metadata is not approved", joined)

    def test_build_refuses_when_gates_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pubspec.yaml").write_text("name: demo\n")
            (root / "android/app").mkdir(parents=True)
            (root / "android/app/build.gradle").write_text(CANONICAL_GROOVY)
            project = find_flutter_project(root)
            with mock.patch.object(play_build, "run_flutter_build") as flutter:
                with self.assertRaises(play_build.BuildError):
                    play_build.build(project)
            flutter.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class RunFlutterBuildTest(unittest.TestCase):
    def test_cleans_before_building(self):
        calls = []
        done = subprocess.CompletedProcess([], 0)
        with mock.patch.object(play_build.shutil, "which", return_value="/bin/flutter"), \
                mock.patch.object(play_build.subprocess, "run", side_effect=lambda cmd, **kw: calls.append(cmd) or done):
            play_build.run_flutter_build(mock.Mock(root="/p"), None)
        self.assertEqual([c[1] for c in calls], ["clean", "build"])

    def test_clean_failure_stops_build(self):
        failed = subprocess.CompletedProcess([], 1)
        with mock.patch.object(play_build.shutil, "which", return_value="/bin/flutter"), \
                mock.patch.object(play_build.subprocess, "run", return_value=failed) as run:
            with self.assertRaises(play_build.BuildError):
                play_build.run_flutter_build(mock.Mock(root="/p"), None)
        self.assertEqual(run.call_count, 1)
