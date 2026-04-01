from google3.devtools.python.blaze.strictdeps import parse_module_specs
from google3.testing.pybase import googletest


class ParseModuleSpecsTest(googletest.TestCase):

  def parse_module_specs(self, *json_strs):
    spec_files = [
        self.create_tempfile(content=json_str).full_path
        for json_str in json_strs
    ]
    return parse_module_specs.parse_module_specs(spec_files)

  def test_basic(self):
    actual = self.parse_module_specs("""
        [{"name": "foo", "type": "PACKAGE",
          "importable_package_attributes": ["one", "two"]
        }]
        """)
    self.assertEqual({'foo'}, actual.packages)
    self.assertEqual(set(), actual.modules)
    self.assertEqual({'foo': {'one', 'two'}}, actual.module_attrs)

  def test_merging(self):
    actual = self.parse_module_specs("""[
        {"name": "pkg1", "type": "PACKAGE",
         "importable_package_attributes": ["one", "two"]},
        {"name": "pkg1", "type": "PACKAGE",
         "importable_package_attributes": ["two", "three"]},
        {"name": "pkg2", "type": "PACKAGE",
         "importable_package_attributes": ["one", "five"]},
        {"name": "mod1", "type": "MODULE"},
        {"name": "mod2", "type": "MODULE"}
        ]""")
    self.assertEqual({'pkg1', 'pkg2'}, actual.packages)
    self.assertEqual({'mod1', 'mod2'}, actual.modules)
    expected_module_attrs = {
        'pkg1': {'one', 'two', 'three'},
        'pkg2': {'one', 'five'}
    }
    self.assertEqual(expected_module_attrs, actual.module_attrs)

  def test_validation(self):
    with self.assertRaisesRegex(ValueError, 'expected top level list'):
      self.parse_module_specs('{}')

    with self.assertRaisesRegex(ValueError, 'expected dict'):
      self.parse_module_specs('[1]')

    with self.assertRaisesRegex(ValueError, 'missing.*name'):
      self.parse_module_specs('[{}]')

    with self.assertRaisesRegex(ValueError, 'expected str for.*name'):
      self.parse_module_specs('[{"name": 1}]')

    with self.assertRaisesRegex(ValueError, 'missing.*type'):
      self.parse_module_specs('[{"name": "foo"}]')

    with self.assertRaisesRegex(ValueError, 'expected.*for.*type'):
      self.parse_module_specs('[{"name": "foo", "type": 1}]')

    with self.assertRaisesRegex(
        ValueError, 'expected list for.*importable_package_attributes'):
      self.parse_module_specs(
          """[{"name": "foo", "type": "PACKAGE", "importable_package_attributes": 1}]"""
      )
    with self.assertRaisesRegex(
        ValueError, 'expected all values.*importable_package_attributes.*str'):
      self.parse_module_specs(
          """[{"name": "foo", "type": "PACKAGE", "importable_package_attributes": [1]}]"""
      )


if __name__ == '__main__':
  googletest.main()
