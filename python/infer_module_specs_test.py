import json
import subprocess
import textwrap

from google3.pyglib import resources
from google3.testing.pybase import googletest


class InferModuleSpecsTest(googletest.TestCase):

  def setUp(self):
    super().setUp()
    self.output = self.create_tempfile('output.json')

  def assertModuleSpecs(self, expected):
    actual = json.loads(self.output.read_text())
    self.assertEqual(expected, actual)

  def assertInferredAttributes(self, expected):
    actual = json.loads(self.output.read_text())
    self.assertCountEqual(expected, actual[0]['importable_package_attributes'])

  def run_main(self, source=None, *, sources=None):
    if sources is None:
      sources = []

    if source:
      sources.append(('modname', source))

    inputs = []
    for name, source in sources:
      src_file = self.create_tempdir().create_file(
          '__init__.py', content=textwrap.dedent(source))
      inputs.append(f'{name}:{src_file.full_path}')

    binary_path = resources.GetResourceFilename(
        'google3/devtools/python/blaze/strictdeps/infer_module_specs'
    )
    return subprocess.run(
        [binary_path, '--out=' + self.output.full_path, *inputs],
        check=True,
        capture_output=True,
        text=True,
    )

  def test_imports_dotted(self):
    source = """
    import a.b
    import a.b.c
    from foo.bar import X
    from foo.bar.baz import Y
    """
    self.run_main(source)
    self.assertInferredAttributes(['a', 'X', 'Y'])

  def test_imports_multiple(self):
    source = """
    import a, b, c
    import m.a, m.b
    from x import x, y, z
    """
    self.run_main(source)
    self.assertInferredAttributes(['a', 'b', 'c', 'm', 'x', 'y', 'z'])

  def test_imports_aliases(self):
    source = """
    import simple_aliased as alias_of_simple
    import X as alias_of_multi_import1, Y as alias_of_multi_import2
    from X import from_name_aliased as alias_of_from_name
    from X import Y as alias_of_multi_from1, Z as alias_of_multi_from2
    """
    self.run_main(source)
    self.assertInferredAttributes([
        'alias_of_simple', 'alias_of_multi_import1', 'alias_of_multi_import2',
        'alias_of_from_name', 'alias_of_multi_from1', 'alias_of_multi_from2'
    ])

  def test_imports_with_parens(self):
    source = """
    from X import (a, b, c)
    """
    self.run_main(source)
    self.assertInferredAttributes(['a', 'b', 'c'])

  def test_import_star(self):
    source = """
    from x import *
    """
    self.run_main(source)
    self.assertInferredAttributes([])

  def test_non_globals_ignored(self):
    source = """
    def func():
      local_attr = 1
      class LocalClass: pass
      import local_import
    class GlobalClass:
      CLASS_VAR = 'foo'
      def class_method(self): pass
    """
    self.run_main(source)
    self.assertInferredAttributes(['func', 'GlobalClass'])

  def test_attribute_assignments(self):
    source = """
    annotated_attr: str = 'asdf'
    unpack1, unpack2 = func()
    star1, *star2, star3 = func()
    plus_equal = 1
    plus_equal += 1
    """
    self.run_main(source)
    self.assertInferredAttributes([
        'annotated_attr', 'unpack1', 'unpack2', 'star1', 'star2', 'star3',
        'plus_equal'
    ])

  def test_no_duplicated_names(self):
    source = """
    from X import Y
    from Z import Y

    attr = 1
    attr = attr + 1

    @typing.overload
    def foo(x: int): pass

    def foo(x: str): pass
    """
    self.run_main(source)
    self.assertInferredAttributes(['Y', 'foo', 'attr'])

  def test_output_deterministic(self):
    sources = [
        ('h_mod', 'import c, b, a'),
        ('a_mod', 'd, e, f = func()'),
        ('z_mod', 'from X import x, y, z'),
        ('m_mod', 'r, h, d = func()'),
    ]
    self.run_main(sources=sources)
    expected = [{
        'name': 'a_mod',
        'type': 'PACKAGE',
        'importable_package_attributes': ['d', 'e', 'f'],
    }, {
        'name': 'h_mod',
        'type': 'PACKAGE',
        'importable_package_attributes': ['a', 'b', 'c'],
    }, {
        'name': 'm_mod',
        'type': 'PACKAGE',
        'importable_package_attributes': ['d', 'h', 'r'],
    }, {
        'name': 'z_mod',
        'type': 'PACKAGE',
        'importable_package_attributes': ['x', 'y', 'z'],
    }]
    self.assertModuleSpecs(expected)

  def test_basic(self):
    source = """
    import simple_import_name
    from X import from_name
    global_attr = 1
    def global_func(): pass
    class GlobalClass: pass
    """
    self.run_main(source)
    self.assertInferredAttributes([
        'simple_import_name', 'from_name', 'global_attr', 'global_func',
        'GlobalClass'
    ])

  def test_walrus_assignment(self):
    source = """
    a = b = (bar := 6)
    """
    self.run_main(source)
    self.assertInferredAttributes(['a', 'b', 'bar'])

  def test_all(self):
    source = """
    from typing import List
    a = 5
    __all__ = ['a']
    """
    self.run_main(source)
    # Maybe this is not the best behavior, but it's what we have been doing.
    self.assertInferredAttributes(['List', '__all__', 'a'])

  def test_unicode(self):
    source = """
    Σ = 'summation'
    """
    self.run_main(source)
    self.assertInferredAttributes(['Σ'])

  def test_error_tells_file(self):
    with self.assertRaises(subprocess.CalledProcessError) as e:
      self.run_main('x = ')
    self.assertIn('__init__.py:1: syntax error', e.exception.stderr)

  def test_modules_and_packages(self):
    inputs = []
    tempdir = self.create_tempdir()
    src_pkg = tempdir.create_file('__init__.py', content='from .mod import a')
    src_mod = tempdir.create_file('mod.py', content='a = 123')
    inputs.append(f'pkg:{src_pkg.full_path}')
    inputs.append(f'pkg.mod:{src_mod.full_path}')

    binary_path = resources.GetResourceFilename(
        'google3/devtools/python/blaze/strictdeps/infer_module_specs'
    )
    subprocess.run(
        [binary_path, '--out=' + self.output.full_path, *inputs],
        check=True,
    )

    expected = [
        {
            'name': 'pkg.mod',
            'type': 'MODULE',
            'importable_package_attributes': [],
        },
        {
            'name': 'pkg',
            'type': 'PACKAGE',
            'importable_package_attributes': ['a'],
        },
    ]
    self.assertModuleSpecs(expected)


if __name__ == '__main__':
  googletest.main()
