import unittest
from unittest import mock

from app_publishing.core.project import ProjectError
from app_publishing.play import signing
from app_publishing.play.console.state import update_state

GRADLE = 'android {\n    defaultConfig {\n        applicationId "np.com.example.guarded"\n    }\n}\n'


class SigningGuardTest(unittest.TestCase):
    def test_refuses_after_release_uploaded(self):
        update_state("np.com.example.guarded", {"release_uploaded": True})
        project = mock.Mock()
        project.gradle_file.name = "build.gradle"
        project.gradle_file.read_text.return_value = GRADLE
        with self.assertRaises(ProjectError):
            signing.setup_keystore(project, {})
        project.keystore_file.exists.assert_not_called()
