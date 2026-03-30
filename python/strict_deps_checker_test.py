import contextlib
import io
import json
import os
import re
import textwrap

from absl import flags

from google3.devtools.python.blaze.strictdeps import strict_deps_checker
from google3.testing.pybase import googletest

FLAGS = flags.FLAGS


def _strip_color(s):
  return re.sub(r'\x1B\[[0-?]*[ -/]*[@-~]', '', s)


class StrictDepsCheckerTest(googletest.TestCase):

  def _create_file(self, relpath, content):
    tf = self.create_tempfile(relpath, content=content)
    self.test_dir = os.path.dirname(tf.full_path)
    return tf.full_path

  def assert_success(self, **checker_kwargs):
    exit_code, stderr = self._run_checker(**checker_kwargs)
    error_msg = (
        f'strict_deps_checker failed: Expected exit code 0, got {exit_code}\n'
        f'==== stderr ====\n{stderr}'
        '===================================='
    )

    self.assertEqual(0, exit_code, error_msg)
    self.assertEqual('', stderr, 'Expected stderr to be empty on success.')
    return stderr

  def assert_failure(self, expected_exit_code=1, **checker_kwargs):
    exit_code, stderr = self._run_checker(**checker_kwargs)
    error_msg = (
        f'strict_deps_checker failed: Expected exit code {expected_exit_code},'
        f' got {exit_code}\n==== stderr ====\n{stderr}================'
    )

    self.assertEqual(expected_exit_code, exit_code, error_msg)
    self.assertIn('Please fix', stderr)
    return stderr

  def _run_checker(self,
                   srcs=None,
                   deps=None,
                   python_version=None,
                   module_specs=None):
    srcs = srcs or []
    deps = deps or []
    deps = [m if ':' in m else 'mod:' + m for m in deps]
    module_specs = module_specs or []

    out_path = self._create_file(self.id() + '_out', '')

    stderr = io.StringIO()
    # chdir to match how Blaze invokes the tool in root of the build directory.
    with contextlib.redirect_stderr(stderr), self._chdir():
      src_map = {self._path_to_module_name(p): p for p in srcs}
      return_code = strict_deps_checker._main_internal(
          '//test:target',
          src_map,
          deps,
          out_path,
          python_version or '3.12',
          dep_module_spec_paths=module_specs,
      )

    stderr = _strip_color(stderr.getvalue())

    return return_code, stderr

  def _path_to_module_name(self, path):
    # This isn't a full implementation, but covers enough for our test purposes.
    # Make paths relative to match what Blaze passes in.
    # Also because the paths represent the module names.
    path = os.path.relpath(path)
    for substr in ('blaze-genfiles/', '.pyc', '.py'):
      path = path.replace(substr, '')
    path = path.replace('/__init__', '')
    return path.replace('/', '.')

  @contextlib.contextmanager
  def _chdir(self):
    old = os.getcwd()
    try:
      os.chdir(self.test_dir)
      yield self.test_dir
    finally:
      os.chdir(old)

  def test_attr_import_pkg_no_submodules(self):
    src = self._create_file('src.py', 'from pkg import UnknownAttr')
    output = self.assert_failure(srcs=[src], deps=['pkg:pkg'])
    self.assertRegex(output, 'Ambiguous.*UnknownAttr.*pkg')

  def test_attr_import_module(self):
    src = self._create_file('src.py', 'from module import AssumedAttr')
    self.assert_success(srcs=[src], deps=['module'])

  def test_module_specs_known_attribute(self):
    src = self._create_file('src.py', 'from pkg import SomeAttr')
    module_spec = self.create_tempfile(
        'foo.modulespec.json',
        content=json.dumps([{
            'name': 'pkg',
            'type': 'PACKAGE',
            'importable_package_attributes': ['SomeAttr']
        }]))
    self.assert_success(srcs=[src], module_specs=[module_spec])

  def test_module_specs_unknown_attribute(self):
    src = self._create_file('src.py', 'from pkg import UnknownAttr')
    module_spec = self.create_tempfile(
        'foo.modulespec.json',
        content=json.dumps([{
            'name': 'pkg',
            'type': 'PACKAGE',
            'importable_package_attributes': ['SomeAttr']
        }]))
    output = self.assert_failure(srcs=[src], module_specs=[module_spec])
    self.assertRegex(output, 'UnknownAttr.*unknown.*attribute')

  def test_module_attrs_mutable(self):
    """Verify that we copy module attr info and can modify it."""
    src = self._create_file(
        'src.py', 'from concurrent import CONCUR_ATTR\n' +
        'from six.moves import SIX_ATTR')
    module_spec = self.create_tempfile(
        'foo.modulespec.json',
        content=json.dumps([{
            'name': 'concurrent',
            'type': 'PACKAGE',
            'importable_package_attributes': ['CONCUR_ATTR']
        }, {
            'name': 'six.moves',
            'type': 'PACKAGE',
            'importable_package_attributes': ['SIX_ATTR']
        }]))
    self.assert_success(srcs=[src], module_specs=[module_spec])

  def test_stdlib_imports(self):
    src = self._create_file('src.py', 'import os')
    self.assert_success(srcs=[src])

  def test_stdlib_attr_imports(self):
    """Sanity check that some stdlib modules work with attr imports."""
    src = self._create_file('src.py',
                            ('from __future__ import print_function\n'
                             'from collections import namedtuple\n'
                             'from enum import Enum\n'
                             'from typing import Mapping, Text , Tuple\n'))
    self.assert_success(srcs=[src])

  def test_typing_extensions_imports(self):
    src = self._create_file('src.py', 'from typing_extensions import Protocol')
    self.assert_success(srcs=[src], deps=['typing_extensions'])

  def test_imports_removed_from_stdlib_3_12(self):
    src = self._create_file(
        'src.py', 'from distutils import version\nimport imp\n'
    )
    output = self.assert_failure(srcs=[src])
    self.assertRegex(output, r'\bdistutils\b.*not provided')
    self.assertRegex(output, r'\bimp\b.*not provided')

  def test_imports_removed_from_stdlib_3_13(self):
    src = self._create_file('src.py', 'from cgi import escape\nimport xdrlib\n')
    output = self.assert_failure(srcs=[src])
    self.assertRegex(output, r'\bcgi\b.*not provided')
    self.assertRegex(output, r'\bxdrlib\b.*not provided')

  def test_google_imports(self):
    src = self._create_file('src.py', ('import google3'))
    self.assert_success(srcs=[src])

    src = self._create_file('src.py', 'from google3 import SomeAttr')
    output = self.assert_failure(srcs=[src])
    self.assertRegex(output, 'Ambiguous import.*SomeAttr.*google3')

  def test_google_stdlib_modifications(self):
    src = self._create_file(
        'src.py',
        textwrap.dedent("""\
        import lib2to3
        import curses
        import bz2
        import readline
        """))

    output = self.assert_failure(srcs=[src])
    self.assertRegex(output, 'lib2to3.*not provided')
    self.assertRegex(output, 'curses.*not provided')
    self.assertRegex(output, 'bz2.*not provided')
    self.assertRegex(output, 'readline.*not provided')

  def test_compression_modules_with_correct_deps(self):
    src = self._create_file(
        'src.py',
        textwrap.dedent("""\
            import bz2
            import gzip
            import lzma
            import zlib
        """),
    )
    self.assert_success(
        srcs=[src],
        deps=['bz2', 'lzma'],
    )

  def test_compression_submodules_without_any_deps(self):
    src = self._create_file(
        'src.py',
        textwrap.dedent("""\
            import compression.bz2
            import compression.gzip
            import compression.lzma
            import compression.zlib
            import compression.zstd
        """),
    )

    for python_version in ('3.12', '3.13', '3.14'):
      with self.subTest(python_version=python_version):
        output = self.assert_failure(srcs=[src], python_version=python_version)

        if python_version >= '3.14':
          self.assertNotRegex(output, r'compression\.gzip\b.+not provided')
          self.assertNotRegex(output, r'compression\.zlib\b.+not provided')
        else:
          self.assertRegex(output, r'compression\.gzip\b.+not provided')
          self.assertRegex(output, r'compression\.zlib\b.+not provided')

        # These are "GOOGLE_REMOVED_MODULES", so they are not available even
        # in 3.14+ by default.
        self.assertRegex(output, r'compression\.bz2\b.+not provided')
        self.assertRegex(output, r'compression\.lzma\b.+not provided')
        self.assertRegex(output, r'compression\.zstd\b.+not provided')

  def test_compression_submodules_with_correct_deps(self):
    src = self._create_file(
        'src.py',
        textwrap.dedent("""\
            import compression.bz2
            import compression.gzip
            import compression.lzma
            import compression.zlib
            import compression.zstd
        """),
    )
    self.assert_success(
        srcs=[src],
        deps=['compression.bz2', 'compression.lzma', 'compression.zstd'],
        python_version='3.14',
    )

  def test_third_party_error(self):
    src = self._create_file('src.py', 'import third_party_lib')
    output = self.assert_failure(srcs=[src])
    self.assertRegex(output, '.*third_party_lib.*Module not provided')

    src = self._create_file('src.py', 'from third_party_lib import attr')
    output = self.assert_failure(srcs=[src])
    self.assertRegex(output, '.*third_party_lib.*not provided')

  def test_third_party_success(self):
    src = self._create_file('src.py', 'import third_party_lib')
    self.assert_success(srcs=[src], deps=['third_party_lib'])

  def test_unicode_source(self):
    unicode_src = '# 🐍'
    src = self._create_file('src.py', unicode_src)
    self.assert_success(srcs=[src])

  def test_unicode_source_py3_syntax(self):
    unicode_src = textwrap.dedent("""\
        # 🐍
        x = f'foo'
        """)
    src = self._create_file('src.py', unicode_src)
    self.assert_success(srcs=[src])

  def test_genfiles(self):
    src = self._create_file('blaze-genfiles/gen_src.py',
                            'import google3.genfile')
    self.assert_success(srcs=[src], deps=['google3.genfile'])

  def test_extensions(self):
    src = self._create_file('src.pyc', ('import google3.compiled\n'
                                        'import google3.cpp'))
    self.assert_success(srcs=[src], deps=['google3.compiled', 'google3.cpp'])

  def test_relative_imports_module(self):
    src = self._create_file('pkg1/pkg2/src.py',
                            ('from . import sibling \n'
                             'from .. import parent\n'
                             'from ..cousinpkg import cousin\n'
                             'from .childpkg import child'))
    self.assert_success(
        srcs=[src],
        deps=[
            'pkg1.pkg2.sibling', 'pkg1.parent', 'pkg1.cousinpkg.cousin',
            'pkg1.pkg2.childpkg.child'
        ])

  def test_relative_imports_package(self):
    src = self._create_file('pkg1/pkg2/__init__.py',
                            ('from . import sibling \n'
                             'from .. import parent\n'
                             'from ..cousinpkg import cousin\n'
                             'from .childpkg import child'))
    self.assert_success(
        srcs=[src],
        deps=[
            'pkg1.pkg2.sibling', 'pkg1.parent', 'pkg1.cousinpkg.cousin',
            'pkg1.pkg2.childpkg.child'
        ])

  def test_star_import_from_module_with_known_attributes(self):
    src = self._create_file('src.py', 'from enum import *')
    self.assert_success(srcs=[src])

  def test_star_import_from_module_without_known_attributes(self):
    src = self._create_file('src.py', 'from module import *')
    self.assert_success(srcs=[src], deps=['module'])

  def test_star_import_from_package_with_known_attributes(self):
    src = self._create_file('src.py', 'from pkg import *')
    module_spec = self.create_tempfile(
        'foo.modulespec.json',
        content=json.dumps([{
            'name': 'pkg',
            'type': 'PACKAGE',
            'importable_package_attributes': ['SomeAttr']
        }]))
    self.assert_success(srcs=[src], module_specs=[module_spec])

  def test_src_imports_other_src(self):
    src = self._create_file('src.py', 'import google3.src2')
    src2 = self._create_file('google3/src2.py', '')
    self.assert_success(srcs=[src, src2])

  def test_parse_error_shows_filename(self):
    src = self._create_file('file_with_error.py', 'junk junk')
    exit_code, stderr = self._run_checker(srcs=[src])
    self.assertEqual(1, exit_code)
    self.assertIn('SyntaxError: invalid syntax', stderr)
    self.assertIn(
        'test_parse_error_shows_filename/file_with_error.py", line 1', stderr
    )
    return stderr

  def test_py3_syntax_parsable(self):
    src = self._create_file('py3_syntax.py', "x = f'{foo}'")
    self.assert_success(srcs=[src])

  def test_py3_syntax_import_styles(self):
    source = """\
import simple
import simple_alias as sa
import simple_multi1, simple_multi2
import simple_multi_alias1 as sma1, simple_multi_alias2 as sma2

from from_imp import from_name
from from_imp import from_alias as fa
from from_imp import from_multi1, from_multi2
from from_imp import from_multi_alias1 as fma1, from_multi_alias2 as fma2

from . import sibling
from .. import parent
from ..cousinpkg import cousin
from .childpkg import child

x = f'{foo}'
        """
    src = self._create_file('pkg1/pkg2/src.py', source)
    self.assert_success(
        srcs=[src],
        deps=[
            'simple', 'simple_alias', 'simple_multi1', 'simple_multi2',
            'simple_multi_alias1', 'simple_multi_alias2', 'from_imp.from_name',
            'from_imp.from_alias', 'from_imp', 'from_imp.from_multi1',
            'from_multi2', 'from_imp.from_multi_alias1',
            'from_imp.from_multi_alias2', 'pkg1.pkg2.sibling', 'pkg1.parent',
            'pkg1.cousinpkg.cousin', 'pkg1.pkg2.childpkg.child'
        ])

  def test_coding_py3(self):
    src = self._create_file('coding.py', '# coding=utf-8')
    self.assert_success(srcs=[src], python_version='3.12')


if __name__ == '__main__':
  googletest.main()
