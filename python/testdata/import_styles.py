# Ignore the various lint errors. This is a test file, so they don't matter.
# pylint: disable=missing-docstring,unused-import,g-multiple-import
# pylint: disable=g-bad-import-order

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

# This is py3-only syntax that won't work in Py2
x: str = 'asdf'
y = f'{x}'
