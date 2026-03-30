# pylint: disable=missing-docstring,unused-import

import __future__
import os
import sys


from absl import app
from absl import flags

from google3.file.base.python import gfs_user
from google3.google.protobuf import any_pb2
from google3.net.rpc.python import pywraprpc
from google3.pyglib import functional
from google3.pyglib import gil_in_stack_dump
from google3.pyglib import resources

from google3.devtools.python.blaze.strictdeps.tests import gen_py
from google3.devtools.python.blaze.strictdeps.tests import strict_test_binary_src


FLAGS = flags.FLAGS


def main(argv):
  if len(argv) > 1:
    raise app.UsageError('Too many command-line arguments.')


if __name__ == '__main__':
  app.run(main)
