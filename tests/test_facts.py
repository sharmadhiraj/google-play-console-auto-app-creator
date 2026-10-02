import json
import tempfile
import unittest
from pathlib import Path

from app_publishing.play import facts as play_facts
from app_publishing.play import preflight as play_preflight
from app_publishing.core.project import find_flutter_project
from app_publishing.core.pubspec import parse_pubspec, split_version
from tests.test_gradle import CANONICAL_GROOVY
from tests.test_preflight import write_png

CONFIG = {"admob_publisher_id": "ca-app-pub-1111111111111111"}

PUBSPEC = """name: demo_app
description: >
  A demo app that does
  useful things.
publish_to: 'none'
version: 1.2.3+45

environment:
  sdk: '>=3.1.3 <4.0.0'

dependencies:
  flutter:
    sdk: flutter

  # comment line
  shared_lib:
    path: ../shared_lib
  google_mobile_ads: ^5.0.0
  http: ^1.2.0
  geolocator: "^10.0.0"

dev_dependencies:
  flutter_lints: ^6.0.0
"""

MANIFEST = """<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET"/>
    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION"/>
    <uses-feature android:name="android.hardware.camera" android:required="false"/>
    <application android:label="@string/app_name">
        <meta-data android:name="com.google.android.gms.ads.APPLICATION_ID"
            android:value="ca-app-pub-9999999999999999~1111111111" />
    </application>
</manifest>
"""


def make_project(root):
    (root / "pubspec.yaml").write_text(PUBSPEC)
    app = root / "android" / "app"
    (app / "src/main/res/values").mkdir(parents=True)
    (app / "build.gradle").write_text(CANONICAL_GROOVY.replace("com.example.app", "np.com.test.demo_app"))
    (app / "src/main/AndroidManifest.xml").write_text(MANIFEST)
    (app / "src/main/res/values/strings.xml").write_text('<resources><string name="app_name">Demo App</string></resources>')
    for rel in ("lib/screens/home.dart", "lib/screens/search.dart", "lib/screens/compare/table.dart",
                "lib/features/map_screen.dart", "lib/models/car.dart"):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    write_png(root / play_preflight.ICON_PATH, 512, 512)
    write_png(root / play_preflight.PHONE_DIR / "01_home.png", 1080, 1920)
    write_png(root / play_preflight.PHONE_DIR / "02_price_map.png", 1080, 1920)
    return find_flutter_project(root)


class PubspecTest(unittest.TestCase):
    def test_parses_scalars_and_dependencies(self):
        spec = parse_pubspec(PUBSPEC)
        self.assertEqual(spec.name, "demo_app")
        self.assertEqual(spec.description, "A demo app that does useful things.")
        self.assertEqual(spec.version, "1.2.3+45")
        self.assertEqual(set(spec.dependencies), {"flutter", "shared_lib", "google_mobile_ads", "http", "geolocator"})
        self.assertEqual(spec.dependencies["geolocator"], "^10.0.0")
        self.assertEqual(spec.dependencies["shared_lib"], "path")

    def test_dev_dependencies_are_not_included(self):
        self.assertNotIn("flutter_lints", parse_pubspec(PUBSPEC).dependencies)

    def test_split_version(self):
        self.assertEqual(split_version("1.2.3+45"), ("1.2.3", "45"))
        self.assertEqual(split_version("1.0.0"), ("1.0.0", ""))


class FactsTest(unittest.TestCase):
    def collect(self):
        with tempfile.TemporaryDirectory() as tmp:
            return play_facts.collect_facts(make_project(Path(tmp)), CONFIG)

    def test_app_and_android_facts(self):
        facts = self.collect()
        self.assertEqual(facts["app"]["name"], "Demo App")
        self.assertEqual(facts["app"]["package"], "np.com.test.demo_app")
        self.assertEqual(facts["app"]["version"], "1.2.3")
        self.assertEqual(facts["app"]["build"], "45")
        self.assertEqual(
            facts["android"]["permissions"],
            ["android.permission.ACCESS_FINE_LOCATION", "android.permission.INTERNET"],
        )
        self.assertEqual(facts["android"]["features"], ["android.hardware.camera"])

    def test_signals_screens_and_captions(self):
        facts = self.collect()
        self.assertEqual(facts["signals"], ["ads", "location", "network"])
        self.assertNotIn("flutter", facts["dependencies"])
        self.assertEqual(facts["screens"], ["Compare", "Home", "Map", "Search"])
        self.assertEqual(facts["screenshot_captions"], ["Home", "Price Map"])

    def test_assets_summary(self):
        facts = self.collect()
        self.assertEqual(
            facts["assets"],
            {"icon": True, "feature_graphic": False, "phone_screenshots": 2, "tablet_screenshots": 0},
        )

    def test_admob_publisher_mismatch_warns(self):
        warnings = self.collect()["warnings"]
        self.assertTrue(any("does not belong to publisher" in w for w in warnings))

    def test_deterministic_and_written_to_runs(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as runs:
            project = make_project(Path(tmp))
            first = play_facts.write_facts(play_facts.collect_facts(project, CONFIG), Path(runs))
            content = first.read_text()
            second = play_facts.write_facts(play_facts.collect_facts(project, CONFIG), Path(runs))
            self.assertEqual(first, second)
            self.assertEqual(second.read_text(), content)
            self.assertEqual(first.parent.name, "np.com.test.demo_app")
            self.assertEqual(json.loads(content)["schema"], 1)


if __name__ == "__main__":
    unittest.main()
