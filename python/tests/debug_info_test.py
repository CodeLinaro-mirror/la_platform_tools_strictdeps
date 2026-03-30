"""Tests for google3.devtools.python.blaze.strictdeps .cdr_debug files."""

import sys

from google3.devtools.python.blaze.strictdeps.tests import debug_info
from google3.pyglib import resources
from google3.testing.pybase import googletest


class DebugInfoTest(googletest.TestCase):

  def test_debug_files_outputs(self):
    debug_files = {}
    for dirpath, unused_dirs, filenames in resources.WalkResources('google3'):
      for filename in filenames:
        if filename.endswith('.cdr_debug.txt'):
          path = f'{dirpath}/{filename}'
          debug_files[path] = debug_info.parse_debug_info(path)

    expected = {
        'google3/devtools/python/blaze/strictdeps/tests/debug_info_test_data_bin-rule.cdr_debug.txt':
            'rule',
        'google3/pyglib/resources-aspect.cdr_debug.txt':
            'aspect',
        'google3/devtools/python/blaze/strictdeps/tests/debug_info_test_data_lib-rule.cdr_debug.txt':
            'rule',
        'google3/devtools/python/blaze/strictdeps/tests/debug_info_test_swig_with_file_in_deps-aspect.cdr_debug.txt':
            'aspect',
    }
    actual = {
        path: info['debug_generator'] for path, info in debug_files.items()
    }
    self.assertEqual(expected, actual)

  def test_verify_json_info(self):
    resource = 'google3/devtools/python/blaze/strictdeps/tests/debug_info_test_data_bin-rule.cdr_debug.txt'
    actual = debug_info.parse_debug_info(resource)
    expected = {
        'debug_generator':
            'rule',
        'target':
            '//devtools/python/blaze/strictdeps/tests:debug_info_test_data_bin',
        'target_type':
            'binary',
        # This isn't strictly correct: the Python version the tests runs
        # as isn't necessarily the same as what the binary whose debug info
        # we're inspecting is. But, it's currently how Blaze works, so it
        # suffices for now.
        'python_version':
            f'{sys.version_info.major}.{sys.version_info.minor}',
        'srcs': [
            'devtools/python/blaze/strictdeps/tests/debug_info_test_data_bin.py'
        ],
        'dep_modules': [{
            'mod_type':
                'mod',
            'name':
                'google3.devtools.python.blaze.strictdeps.tests.debug_info_test_data_lib',
        }, {
            'mod_type':
                'mod',
            'name':
                'google3.devtools.python.blaze.strictdeps.tests.debug_info_test_swig_with_file_in_deps',
        }, {
            'mod_type': 'mod',
            'name': 'google3.pyglib.resources'
        }],
        'origins': [
            {
                'dep':
                    '//devtools/python/blaze/strictdeps/tests:debug_info_test_data_lib',
                'kind':
                    'py_library',
                'provides': [{
                    'mod_type':
                        'mod',
                    'name':
                        'google3.devtools.python.blaze.strictdeps.tests.debug_info_test_data_lib',
                }]
            },
            {
                'dep':
                    '//devtools/python/blaze/strictdeps/tests:debug_info_test_swig_with_file_in_deps',
                'kind':
                    'py_wrap_cc',
                'provides': [{
                    'mod_type':
                        'mod',
                    'name':
                        'google3.devtools.python.blaze.strictdeps.tests.debug_info_test_swig_with_file_in_deps',
                }]
            },
            {
                'dep':
                    '//pyglib:resources',
                'kind':
                    'py_library',
                'provides': [{
                    'mod_type': 'mod',
                    'name': 'google3.pyglib.resources',
                },],
            },
        ],
        'dep_module_specs': [],
    }
    self.assertSameStructure(expected, actual, aname='expected', bname='actual')


if __name__ == '__main__':
  googletest.main()
