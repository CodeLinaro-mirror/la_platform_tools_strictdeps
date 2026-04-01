import ast
import os
import textwrap

from google3.devtools.python.blaze.strictdeps import ast_util
from google3.pyglib import resources
from google3.testing.pybase import googletest
from google3.testing.pybase import parameterized

_TESTDATA_DIR = 'google3/devtools/python/blaze/strictdeps/testdata/'

_EXPECTED = textwrap.dedent("""
  from . import sibling
  from .. import parent
  from ..cousinpkg import cousin
  from .childpkg import child
  from from_imp import from_alias as fa
  from from_imp import from_multi1, from_multi2
  from from_imp import from_multi_alias1 as fma1, from_multi_alias2 as fma2
  from from_imp import from_name
  import simple
  import simple_alias as sa
  import simple_multi1, simple_multi2
  import simple_multi_alias1 as sma1, simple_multi_alias2 as sma2
""").strip()


class AstUtilTest(parameterized.TestCase):

  def test_src_from_import_node(self):
    test_file = resources.GetResourceFilename(
        os.path.join(_TESTDATA_DIR, 'import_styles.py'))
    with open(test_file) as fp:
      source = fp.read()

    module = ast.parse(source, filename=test_file)
    import_nodes = [
        node for node in module.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    # Sort them because we don't care about the order
    # Join them into a large string for nicer failure diffs
    actual = '\n'.join(
        sorted(ast_util.src_from_import_node(node) for node in import_nodes))
    self.assertEqual(_EXPECTED, actual)


if __name__ == '__main__':
  googletest.main()
