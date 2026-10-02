import unittest

from app_publishing.core import gradle

CANONICAL_GROOVY = """plugins {
    id "com.android.application"
}

def keystorePropertiesFile = rootProject.file("keystore.properties")
def keystoreProperties = new Properties()
keystoreProperties.load(new FileInputStream(keystorePropertiesFile))

android {
    namespace "com.example.app"

    defaultConfig {
        applicationId "com.example.app"
    }

    signingConfigs {
        release {
            storeFile file(keystoreProperties['RELEASE_STORE_FILE'])
            storePassword keystoreProperties['RELEASE_STORE_PASSWORD']
            keyAlias keystoreProperties['RELEASE_KEY_ALIAS']
            keyPassword keystoreProperties['RELEASE_STORE_PASSWORD']
        }
    }

    buildTypes {
        release {
            signingConfig signingConfigs.release
        }
    }
}
"""

DEBUG_TEMPLATE_GROOVY = """plugins {
    id "com.android.application"
}

android {
    namespace "com.example.app"

    defaultConfig {
        applicationId "com.example.app"
    }

    buildTypes {
        release {
            signingConfig signingConfigs.debug
        }
    }
}
"""

KOTLIN_TEMPLATE = """plugins {
    id("com.android.application")
}

android {
    namespace = "com.example.app"

    defaultConfig {
        applicationId = "com.example.app"
    }

    buildTypes {
        release {
            // TODO: Add your own signing config for the release build.
            // Signing with the debug keys for now, so `flutter run --release` works.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}
"""

NO_BUILD_TYPES = """plugins {
    id "com.android.application"
}

android {
    namespace "com.example.app"
}
"""

IF_EXISTS_VARIANT = """plugins {
    id "com.android.application"
}

def keystorePropertiesFile = rootProject.file("key.properties")
def keystoreProperties = new Properties()
if (keystorePropertiesFile.exists()) {
    keystoreProperties.load(new FileInputStream(keystorePropertiesFile))
}

android {
    signingConfigs {
        release {
            keyAlias keystoreProperties['keyAlias']
        }
    }
    buildTypes {
        release {
            signingConfig signingConfigs.release
        }
    }
}
"""


class PatchSigningTest(unittest.TestCase):
    def assert_canonical_groovy(self, text):
        self.assertEqual(text.count("signingConfigs {"), 1)
        self.assertEqual(text.count("signingConfig signingConfigs.release"), 1)
        self.assertNotIn("signingConfigs.debug", text)
        self.assertNotIn("keystorePropertiesFile", text)
        self.assertIn("keystoreProperties['RELEASE_KEY_ALIAS']", text)
        self.assertEqual(text.count("{"), text.count("}"))

    def test_canonical_groovy_is_normalised(self):
        self.assert_canonical_groovy(gradle.patch_signing(CANONICAL_GROOVY, gradle.GROOVY))

    def test_debug_template_groovy(self):
        self.assert_canonical_groovy(gradle.patch_signing(DEBUG_TEMPLATE_GROOVY, gradle.GROOVY))

    def test_missing_build_types_is_created(self):
        self.assert_canonical_groovy(gradle.patch_signing(NO_BUILD_TYPES, gradle.GROOVY))

    def test_if_exists_variant_with_key_properties(self):
        text = gradle.patch_signing(IF_EXISTS_VARIANT, gradle.GROOVY)
        self.assert_canonical_groovy(text)
        self.assertNotIn("key.properties", text)
        self.assertNotIn("keyAlias keystoreProperties['keyAlias']", text)

    def test_kotlin_template(self):
        text = gradle.patch_signing(KOTLIN_TEMPLATE, gradle.KOTLIN)
        self.assertIn("import java.util.Properties", text)
        self.assertIn("import java.io.FileInputStream", text)
        self.assertIn('signingConfig = signingConfigs.getByName("release")', text)
        self.assertNotIn('getByName("debug")', text)
        self.assertNotIn("TODO: Add your own signing config", text)
        self.assertEqual(text.count("{"), text.count("}"))

    def test_idempotent(self):
        for source, dialect in (
            (CANONICAL_GROOVY, gradle.GROOVY),
            (DEBUG_TEMPLATE_GROOVY, gradle.GROOVY),
            (NO_BUILD_TYPES, gradle.GROOVY),
            (IF_EXISTS_VARIANT, gradle.GROOVY),
            (KOTLIN_TEMPLATE, gradle.KOTLIN),
        ):
            once = gradle.patch_signing(source, dialect)
            self.assertEqual(gradle.patch_signing(once, dialect), once)

    def test_braces_in_comments_and_strings_are_ignored(self):
        source = DEBUG_TEMPLATE_GROOVY.replace(
            'namespace "com.example.app"',
            'namespace "com.example.app"\n    // stray { brace in comment\n    def s = "}"',
        )
        self.assert_canonical_groovy(gradle.patch_signing(source, gradle.GROOVY))

    def test_no_android_block_raises(self):
        with self.assertRaises(gradle.GradlePatchError):
            gradle.patch_signing("plugins { id 'x' }\n", gradle.GROOVY)

    def test_application_id(self):
        self.assertEqual(gradle.read_application_id(CANONICAL_GROOVY), "com.example.app")
        self.assertEqual(gradle.read_application_id(KOTLIN_TEMPLATE), "com.example.app")


if __name__ == "__main__":
    unittest.main()
