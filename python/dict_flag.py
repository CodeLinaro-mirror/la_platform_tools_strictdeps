"""Defines a dict flag types for verifiers.

Provides DEFINE_dict flag constructors.  It parses and validates command-line
flags, resulting in a member of FLAGS that is of type dict.
"""

import collections
import collections.abc

from absl import flags

FLAGS = flags.FLAGS

DEFAULT_KEY_VALUE_SEPARATOR = ':'

# Add this module to absl's exclusion set for determining the calling modules.
flags.disclaim_key_flags()


def DEFINE_dict(  # pylint: disable=invalid-name,g-doc-args
    name,
    default,
    help_string,
    key_value_separator=DEFAULT_KEY_VALUE_SEPARATOR,
    flag_values=FLAGS,
    split_from_right=False,
    **args,
):
  """Returns a dict flag.

  A dict flag is multiply-specified, with each instance defining one of its
  items.  Each instance is of the form "key:value", and is parsed to the dict
  entry (key, value), with 'key' and 'value' preserved as strings.  Splitting is
  performed on the first separator; any subsequent separators will be included
  in the value. The default separator is a colon (":").

  Order is preserved: key iteration order matches the command line order.

  All keys must be unique.

  Example usage: --foo=key1:value1 --foo=key2:value2

  WARNING: Trying to invoke the flag once with multiple key:value pairs may
  sometimes work but is highly dependent on syntax and quoting. Do not do this.

  The default value may be None, a single string, or a list of strings as they
  would be specified on the command line.

  Args: Analogous to other flags.DEFINE_* functions.

  Returns:
    a handle to a defined dict flag.
  """
  parser = DictEntryParser(
      key_value_separator=key_value_separator, split_from_right=split_from_right
  )
  serializer = DictEntrySerializer(key_value_separator=key_value_separator)
  kw_required = {k: v for k, v in args.items() if k == 'required'}
  args = {k: v for k, v in args.items() if k != 'required'}
  return flags.DEFINE_flag(
      DictFlag(
          parser,
          serializer,
          name,
          default,
          help_string,
          key_value_separator,
          **args,
      ),
      flag_values,
      **kw_required,
  )


class DictEntryParser(flags.ArgumentParser):
  """Parse a single "key:value" instance of the flag."""

  def __init__(
      self,
      key_value_separator=DEFAULT_KEY_VALUE_SEPARATOR,
      split_from_right=False,
  ):
    """Initializes a DictEntryParser.

    Args:
      key_value_separator: The string which separates keys and values within a
        key-value pair.
      split_from_right: If True, split the key-value pair from the right in case
        the key-value pair contains multiple separators.
    """
    super(DictEntryParser, self).__init__()
    self._key_value_separator = key_value_separator
    self._split_from_right = split_from_right

  def parse(self, entry):
    if self._split_from_right:
      substrings = entry.rsplit(self._key_value_separator, 1)
    else:
      substrings = entry.split(self._key_value_separator, 1)
    if len(substrings) != 2:
      raise ValueError('Specify entries in the form "key%svalue".' %
                       (self._key_value_separator))
    return (substrings[0], substrings[1])

  def flag_type(self):
    return 'tuple'


class DictEntrySerializer(flags.ArgumentSerializer):

  def __init__(self, key_value_separator=DEFAULT_KEY_VALUE_SEPARATOR):
    self._key_value_separator = key_value_separator

  def serialize(self, value):
    """Serializes a single dictionary entry."""
    return '%s%s%s' % (value[0], self._key_value_separator, value[1])


class DictFlag(flags.Flag):
  """Class for specifying a dict with a multi-valued flag.

  This is roughly modeled after flags.MultiFlag, however a MultiFlag exposes a
  List[T] of values, while this flag consolidates all values into a single
  Dict[Text, Text]. This makes DictFlag's signature incompatible with that of
  MultiFlag, so we inherit directly from Flag instead.
  """

  def __init__(self, parser, serializer, name, default, help_string,
               key_value_separator, *args, **kwargs):
    super(DictFlag, self).__init__(parser, serializer, name, default,
                                   help_string, *args, **kwargs)

  def _get_parsed_value_as_string(self, value):
    """Returns parsed flag value as string."""
    if value is None:
      return None

    parsed_value_as_string_list = [
        super(DictFlag, self)._get_parsed_value_as_string(item)
        for item in value.items()
    ]
    return ', '.join(parsed_value_as_string_list)

  def parse(self, arguments):
    """Parses a single instance of a dict flag, or its default list of values.

    Args:
      arguments: If parsing the default, either None, a string, or a list of
        strings.  If parsing a user-specified flag, a string corresponding to a
        single instance of the flag.
    """
    new_values = self._parse(arguments)
    if self.present and self.value is not None:
      self.value.update(new_values)  # pytype: disable=attribute-error
    else:
      self.value = new_values
    self.present += len(new_values)

  def _parse(self, arguments):
    if isinstance(arguments, collections.abc.Iterable) and not isinstance(
        arguments, str
    ):
      arguments = list(arguments)

    if not isinstance(arguments, list):
      arguments = [arguments]

    return collections.OrderedDict(
        super(DictFlag, self)._parse(item) for item in arguments)

  def _serialize(self, value):
    """Serializes the DictFlag."""
    if not self.serializer:
      raise flags.Error('Serializer not present for flag %s' % self.name)

    if value is None:
      return ''

    # Since the .pyi stub for the flags module does not expose the _serialize
    # method, the type checker raises an attribute-error here.
    serialized_items = [
        super(DictFlag, self)._serialize(item) for item in value.items()  # pytype: disable=attribute-error
    ]

    return '\n'.join(serialized_items)

  def flag_type(self):
    return 'dict'
