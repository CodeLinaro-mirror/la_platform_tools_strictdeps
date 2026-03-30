import collections
import json
import unittest

from absl import flags

from google3.devtools.python.blaze.strictdeps import parse_module_specs
from google3.devtools.python.blaze.strictdeps.tests import debug_info
from google3.testing.pybase import googletest

_EXPECTED_ALLOWED_IMPORTS = flags.DEFINE_list(
    'expected_allowed_imports', [],
    'The imports and srcs that the cdr_debug info is expected to have')
_EXPECTED_PKG_ATTRIBUTES_JSON = flags.DEFINE_string(
    'expected_pkg_attributes_json', '',
    'JSON encoded string; the expected values for the pkg_modules value '
    'from the cdr_debug file')
_CDR_NAME = flags.DEFINE_string('cdr_name', '', 'Name of the cdr_file to check')
_CDR_DEBUG_DIR = 'google3/devtools/python/blaze/strictdeps/tests'


class AllowedImportsTest(googletest.TestCase):

  def setUp(self):
    super().setUp()
    if not _CDR_NAME.value:
      raise AssertionError(
          '--cdr_name must be set. If running this test directly using '
          "blaze-bin, flags from the test's `args` attribute must be "
          'manually passed')

  def get_debug(self):
    basename = _CDR_NAME.value
    for suffix in ('rule', 'aspect'):
      try:
        return debug_info.parse_debug_info(
            f'{_CDR_DEBUG_DIR}/{basename}-{suffix}.cdr_debug.txt')
      except FileNotFoundError:
        continue
    raise Exception(f'Unable to find a debug info resource for {basename}')

  def test_allowed_imports(self):
    # Use a subTest so the file name we read shows up in errors.
    with self.subTest(cdr_name=_CDR_NAME.value):
      debug = self.get_debug()
      actual = {entry['name'] for entry in debug.get('dep_modules', [])}
      # The checker tool automatically adds srcs to the set of allowed imports.
      actual.update(debug.get('srcs', []))
      # The checker reads and allows what's in the module spec files.
      parsed_specs = parse_module_specs.parse_module_specs(
          debug['dep_module_specs'])
      actual.update(parsed_specs.packages)
      actual.update(parsed_specs.modules)

      self.assertEqual(set(_EXPECTED_ALLOWED_IMPORTS.value), actual)

  def test_pkg_attributes(self):
    if not _EXPECTED_PKG_ATTRIBUTES_JSON.value:
      raise unittest.SkipTest('--expected_pkg_attributes_json omitted')

    expected_pkg_attributes = json.loads(_EXPECTED_PKG_ATTRIBUTES_JSON.value)
    expected_pkg_attributes = {
        key: set(values)
        for key, values in expected_pkg_attributes['values'].items()
    }

    debug = self.get_debug()
    actual_pkg_attributes = collections.defaultdict(set)
    parsed_specs = parse_module_specs.parse_module_specs(
        debug['dep_module_specs'])

    self.assertEqual(expected_pkg_attributes, parsed_specs.module_attrs)


if __name__ == '__main__':
  googletest.main()
