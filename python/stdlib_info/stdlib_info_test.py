import importlib
import sys

from google3.devtools.python.stdlib_info import stdlib_info
from google3.testing.pybase import googletest
from google3.testing.pybase import parameterized


class StdlibInfoTest(parameterized.TestCase):

  @parameterized.named_parameters(
      ('py3_google', 3, 'google'),
      ('py3_cpython', 3, 'cpython'),
      ('py3_default', 3, None),
  )
  def test_get_stdlib(self, major, impl):
    lib = stdlib_info.get_stdlib(major=major, implementation=impl)
    self.assertEqual(major, lib.version.major)
    if impl:
      self.assertEqual(impl, lib.implementation)
    else:
      self.assertIsNotNone(lib.implementation)

    self.assertIn('os', lib.module_names)
    # Sanity check some basic modules
    self.assertTrue(lib.is_stdlib_module('sys'))
    self.assertTrue(lib.is_stdlib_module('os.path'))
    self.assertIsNotNone(lib.module_attrs)


class CurrentGoogleRuntimeStdlibTest(object):
  """Verify that the stdlib info for the current runtime makes sense.

  This is a sanity check to prevent incorrect/misnamed/etc modules in
  the stdlib infos from sneaking in. It's pretty easy to fat-finger, omit
  or add a module where it should or shouldn't be.
  """

  def setUp(self):
    super(CurrentGoogleRuntimeStdlibTest, self).setUp()
    self.major = sys.version_info.major
    self.minor = sys.version_info.minor

  def test_google_stdlib(self):
    google_lib = stdlib_info.get_stdlib(
        self.major, self.minor, implementation='google')
    cpython_lib = stdlib_info.get_stdlib(
        self.major, self.minor, implementation='cpython')

    all_names = google_lib.module_names | cpython_lib.module_names

    # These are modules that may or may not exist, depending on the
    # platform and build options.
    optional_modules = {
        'ctypes.wintypes',  # Windows
        'distutils.command.bdist_msi',  # Windows
        'distutils.command.bdist_packager',  # Seems to be optional?
        'distutils.command.bdist_wininst',  # Windows
        'distutils.cygwinccompiler',  # Windows
        'encodings.mbcs',  # Windows
        'fpectl',  # Optional in stdlib
        'msilib',  # Windows
        'msvcrt',  # Windows
        'winreg',  # Windows
        'winsound',  # Windows
    }

    all_names = all_names - optional_modules

    successes = set()
    failures = set()
    for name in all_names:
      try:
        importlib.import_module(name)
      except ImportError:
        failures.add(name)
      else:
        successes.add(name)

    # The .module_names are a frozenset, so convert it to normal set.
    expected_failures = set(cpython_lib.module_names - google_lib.module_names)
    # readline is included by the test framework, so it'll succeed even though
    # it isn't normally available.
    expected_failures.remove('readline')
    self.assertEqual(expected_failures, failures)

    expected_successes = set(google_lib.module_names - optional_modules)
    # Added by the test framework
    expected_successes.add('readline')
    self.assertEqual(expected_successes, successes)

  def test_module_attrs(self):
    google_lib = stdlib_info.get_stdlib(self.major, implementation='google')

    failures = set()
    for module_name, attr_names in google_lib.module_attrs.items():
      module = importlib.import_module(module_name)
      for attr_name in sorted(attr_names):
        try:
          getattr(module, attr_name)
        except AttributeError:
          failures.add((module, attr_name))

    self.assertEmpty(failures)


if __name__ == '__main__':
  googletest.main()
