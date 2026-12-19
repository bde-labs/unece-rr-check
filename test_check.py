import ast
import contextlib
import hashlib
import io
import os
import random
import stat
import subprocess
import sys
import unittest
from unittest import mock

from unece_rr_check import cli


class Output:
    def __init__(self):
        self.buffer = io.BytesIO()

    def write(self, text):
        self.buffer.write(text.encode('utf-8'))


class CheckTests(unittest.TestCase):
    def run_cli(self, args, data=None):
        out, err = Output(), io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, 'argv', ['unece-rr-check'] + args))
            stack.enter_context(mock.patch.object(sys, 'stdout', out))
            stack.enter_context(mock.patch.object(sys, 'stderr', err))
            if data is not None:
                stack.enter_context(mock.patch.object(cli.os, 'lstat', return_value=mock.Mock(st_mode=stat.S_IFREG)))
                stack.enter_context(mock.patch.object(cli.os, 'open', return_value=42))
                stack.enter_context(mock.patch.object(cli.os, 'read', side_effect=[data, b''] if len(data) < 65537 else [data]))
                stack.enter_context(mock.patch.object(cli.os, 'close'))
            status = cli.main()
        return status, out.buffer.getvalue(), err.getvalue().encode()

    def assert_line(self, data, output, status=0):
        self.assertEqual(self.run_cli(['input'], data), (status, output + b'\n', b''))

    def test_clean_sample(self):
        result = self.run_cli(['samples/clean.txt'])
        self.assertEqual(result, (0, b'unece 99 0.5 ZX9 "north bin"\n', b''))
        self.assertEqual(hashlib.md5(result[1]).hexdigest(), '88adb55cebf2010af0c056f1d5487607')
        with open('samples/clean.txt', 'rb') as source:
            self.assertEqual(source.read(), b'UNECE 99 0.5 ZX9 "north bin"\n')

    def test_failing_sample(self):
        result = self.run_cli(['samples/failing.txt'])
        self.assertEqual(result, (1, b'error bad-value\n', b''))
        self.assertEqual(hashlib.md5(result[1]).hexdigest(), '49559be67e37adf5d09dab30bb6a1acb')
        with open('samples/failing.txt', 'rb') as source:
            self.assertEqual(source.read(), b'UNECE 99 1.0 ZX9\n')

    def test_missing_file(self):
        with mock.patch.object(cli.os, 'lstat', side_effect=FileNotFoundError):
            self.assertEqual(self.run_cli(['missing-file']), (1, b'error unreadable\n', b''))

    def test_directory(self):
        self.assertEqual(self.run_cli(['.']), (1, b'error unreadable\n', b''))

    def test_read_errno_21(self):
        real_open, real_read = os.open, os.read
        with mock.patch.object(cli.os, 'open', wraps=real_open) as opened, mock.patch.object(cli.os, 'read', wraps=real_read) as read:
            self.assertEqual(self.run_cli(['.']), (1, b'error unreadable\n', b''))
            opened.assert_called_once()
            read.assert_called_once()

    def test_symlink(self):
        with mock.patch.object(cli.os, 'lstat', return_value=mock.Mock(st_mode=stat.S_IFLNK)), mock.patch.object(cli.os, 'open') as opened:
            self.assertEqual(self.run_cli(['link']), (1, b'error symlink\n', b''))
            opened.assert_not_called()

    def test_carriage_return_filename(self):
        with mock.patch.object(cli.os, 'lstat', return_value=mock.Mock(st_mode=stat.S_IFREG)) as status, mock.patch.object(cli.os, 'open', return_value=42) as opened, mock.patch.object(cli.os, 'read', side_effect=[b'UNECE 99 - ZX9', b'']), mock.patch.object(cli.os, 'close'):
            self.assertEqual(self.run_cli(['a\rb']), (0, b'unece 99 - ZX9\n', b''))
            status.assert_called_once_with('a\rb')
            opened.assert_called_once_with('a\rb', os.O_RDONLY)

    def test_help(self):
        for arg in ('-h', '--help'):
            with self.subTest(arg=arg), mock.patch.object(cli.os, 'lstat') as status, mock.patch.object(cli.os, 'open') as opened:
                code, out, err = self.run_cli([arg])
                self.assertEqual((code, err), (0, b''))
                self.assertIn(b'unece-rr-check', out)
                self.assertEqual(out.count(b'\n'), 1)
                status.assert_not_called()
                opened.assert_not_called()

    def test_help_columns(self):
        outputs = []
        for columns in ('40', '120'):
            with mock.patch.dict(os.environ, {'COLUMNS': columns}):
                code, out, err = self.run_cli(['--help'])
            self.assertEqual((code, err), (0, b''))
            outputs.append(out.split())
        self.assertEqual(*outputs)

    def assert_usage(self, args):
        with mock.patch.object(cli.os, 'lstat') as status, mock.patch.object(cli.os, 'open') as opened:
            self.assertEqual(self.run_cli(args), (2, b'', b'usage: unece-rr-check <file>\n'))
            status.assert_not_called()
            opened.assert_not_called()

    def test_usage_no_args(self):
        self.assert_usage([])

    def test_usage_unknown_flag(self):
        self.assert_usage(['--nope'])

    def test_usage_newline_argument(self):
        self.assert_usage(['a\nb'])

    def test_module_package_and_cli(self):
        for module in ('unece_rr_check', 'unece_rr_check.cli'):
            result = subprocess.run([sys.executable, '-B', '-m', module, 'samples/clean.txt'], capture_output=True)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'unece 99 0.5 ZX9 "north bin"\n', b''))

    def test_no_network_imports(self):
        for name in ('__init__.py', '__main__.py', 'cli.py'):
            with open(os.path.join('unece_rr_check', name), encoding='utf-8') as source:
                tree = ast.parse(source.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.split('.')[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [(node.module or '').split('.')[0]]
                else:
                    continue
                self.assertFalse(set(names) & {'socket', 'urllib', 'http', 'ipaddress', 'base64'})

    def test_fuzz_short_random(self):
        rng = random.Random(3070)
        for _ in range(500):
            data = bytes(rng.randrange(256) for _ in range(rng.randrange(64)))
            status, output, err = self.run_cli(['input'], data)
            self.assertEqual(err, b'')
            self.assertIn(status, (0, 1))
            self.assertTrue(output.endswith(b'\n'))
            if status == 0:
                self.assertTrue(all(32 <= byte <= 126 for byte in output[:-1]))


# Each case exercises the CLI, including its output streams and exit status.
CASES = {
    'value_dash': (b'UNECE 99 - ZX9\n', b'unece 99 - ZX9'),
    'value_unknown': (b'UNECE 99 ? ZX9\n', b'unece 99 ? ZX9'),
    'value_zero': (b'UNECE 99 0 ZX9\n', b'unece 99 0 ZX9'),
    'value_neg_18': (b'UNECE 99 -18 ZX9\n', b'unece 99 -18 ZX9'),
    'value_half': (b'UNECE 99 0.5 ZX9\n', b'unece 99 0.5 ZX9'),
    'value_precision_zero': (b'UNECE 99 1(0) ZX9\n', b'unece 99 1(0) ZX9'),
    'value_precision_unknown': (b'UNECE 99 1(?) ZX9\n', b'unece 99 1(?) ZX9'),
    'value_neg_fraction': (b'UNECE 99 -0.5 ZX9\n', b'unece 99 -0.5 ZX9'),
    'value_precision_posnum': (b'UNECE 99 2(0.5) ZX9\n', b'unece 99 2(0.5) ZX9'),
    'value_zero_with_precision': (b'UNECE 99 0(0) ZX9\n', b'unece 99 0(0) ZX9'),
    'value_zero_unknown_precision': (b'UNECE 99 0(?) ZX9\n', b'unece 99 0(?) ZX9'),
    'value_neg_with_precision': (b'UNECE 99 -18(1) ZX9\n', b'unece 99 -18(1) ZX9'),
    'value_precision_fraction': (b'UNECE 99 1(0.5) ZX9\n', b'unece 99 1(0.5) ZX9'),
    'missing_code': (b'UNECE 99 -\n', b'error bad-shape'),
    'mnemonic_only': (b'UNECE\n', b'error bad-shape'),
    'sixth_token': (b'UNECE 99 - ZX9 "a" extra\n', b'error bad-shape'),
    'iso': (b'ISO 99 - ZX9\n', b'error bad-type'),
    'iso_alone': (b'ISO\n', b'error bad-type'),
    'lower_mnemonic': (b'unece 99 - ZX9\n', b'unece 99 - ZX9'),
    'mixed_mnemonic': (b'uNeCe 99 - ZX9\n', b'unece 99 - ZX9'),
    'unrecognized_rec': (b'UNECE 3bis - ZX9\n', b'unece 3bis - ZX9'),
    'unrecognized_code': (b'UNECE 99 - CODE-1\n', b'unece 99 - CODE-1'),
    'rec_leading_quote': (b'UNECE "99" - ZX9\n', b'error bad-token'),
    'code_quote_wins_over_value': (b'UNECE 99 1.0 "Z"\n', b'error bad-token'),
    'code_interior_quote_wins_over_value': (b'UNECE 99 1.0 ZX"9\n', b'error bad-token'),
    'rec_interior_quote': (b'UNECE 9"9 - ZX9\n', b'error bad-token'),
    'rec_high_byte': (b'UNECE \xc3 - A\n', b'error bad-token'),
    'grouping_paren_wins_over_type': (b'(ISO 99 - ZX9)\n', b'error bad-shape'),
    'paren_in_quoted_code': (b'UNECE 99 - "ZX(9)"\n', b'error bad-shape'),
    'paren_in_descriptor': (b'UNECE 99 - ZX9 "a(b)"\n', b'unece 99 - ZX9 "a(b)"'),
    'crlf': (b'UNECE 99 - ZX9\r\n', b'error bad-shape'),
    'no_trailing_lf': (b'UNECE 99 - ZX9', b'unece 99 - ZX9'),
    'two_lfs': (b'UNECE 99 - ZX9\n\n', b'error bad-shape'),
    'tab_separators': (b'UNECE\t99\t-\tZX9\n', b'unece 99 - ZX9'),
    'vertical_tab': (b'UNECE\x0b99 - ZX9\n', b'error bad-shape'),
    'comment': (b'UNECE 99 - ZX9 ; note\n', b'unece 99 - ZX9'),
    'semicolon_in_descriptor': (b'UNECE 99 - ZX9 "a;b"\n', b'unece 99 - ZX9 "a;b"'),
    'semicolon_cuts_code': (b'UNECE 99 - ZX;9\n', b'unece 99 - ZX'),
    'backslash_does_not_hide_semicolon': (b'UNECE 99 - ABC\\;note\n', b'unece 99 - ABC\\'),
    'empty': (b'\n', b'error bad-shape'),
    'comment_only': (b'; hello\n', b'error bad-shape'),
    'repeated_spaces': (b'  UNECE   99  -   ZX9  \n', b'unece 99 - ZX9'),
    'empty_descriptor': (b'UNECE 99 - ZX9 ""\n', b'unece 99 - ZX9 ""'),
    'unclosed_descriptor': (b'UNECE 99 - ZX9 "abc\n', b'error bad-string'),
    'unclosed_trailing_backslash': (b'UNECE 99 - ZX9 "abc\\\n', b'error bad-string'),
    'unclosed_bad_escape': (b'UNECE 99 - ZX9 "\\256\n', b'error bad-string'),
    'glued_descriptor': (b'UNECE 99 - ZX9 "abc"x\n', b'error bad-string'),
    'glued_bad_escape': (b'UNECE 99 - ZX9 "\\256"x\n', b'error bad-string'),
    'unquoted_descriptor': (b'UNECE 99 - ZX9 hello\n', b'error bad-string'),
    'escape_256': (b'UNECE 99 - ZX9 "\\256"\n', b'error bad-escape'),
    'escape_000': (b'UNECE 99 - ZX9 "\\000"\n', b'unece 99 - ZX9 "\\000"'),
    'escape_quote': (b'UNECE 99 - ZX9 "say \\"hi\\""\n', b'unece 99 - ZX9 "say \\"hi\\""'),
    'escape_backslash': (b'UNECE 99 - ZX9 "a\\\\b"\n', b'unece 99 - ZX9 "a\\\\b"'),
    'escape_short': (b'UNECE 99 - ZX9 "\\12"\n', b'error bad-escape'),
    'bad_value_wins_over_escape': (b'UNECE 99 1.0 ZX9 "\\256"\n', b'error bad-value'),
    'bad_type_wins_over_count': (b'ISO 99 - ZX9 extra extra\n', b'error bad-type'),
    'bad_token_wins_over_bad_value': (b'UNECE "20" 00 ZX9\n', b'error bad-token'),
    'bad_length_wins_over_grammar': (b'UNECE 99 ' + b'1' * 256 + b' ZX9\n', b'error bad-length'),
    'rec_255': (b'UNECE ' + b'A' * 255 + b' - ZX9\n', b'unece ' + b'A' * 255 + b' - ZX9'),
    'rec_256': (b'UNECE ' + b'A' * 256 + b' - ZX9\n', b'error bad-length'),
    'code_255': (b'UNECE 99 - ' + b'B' * 255 + b'\n', b'unece 99 - ' + b'B' * 255),
    'code_256': (b'UNECE 99 - ' + b'B' * 256 + b'\n', b'error bad-length'),
    'value_255': (b'UNECE 99 ' + b'1' * 255 + b' ZX9\n', b'unece 99 ' + b'1' * 255 + b' ZX9'),
    'descriptor_256': (b'UNECE 99 - ZX9 "' + b'C' * 256 + b'"\n', b'unece 99 - ZX9 "' + b'C' * 256 + b'"'),
    'too_large': (b'A' * 65537, b'error too-large'),
    'cap_exact': (b'A' * 65536, b'error bad-type'),
}

for name, value in {
    'value_00': b'00', 'value_neg_zero': b'-0', 'value_trailing_zero': b'1.0',
    'value_two_trailing_zeros': b'1.10', 'value_unknown_with_precision': b'?(1)',
    'value_plus': b'+1', 'value_precision_leading_zero': b'1(01)',
    'value_precision_negative': b'1(-1)', 'value_precision_trailing_zero': b'1(1.0)',
    'value_empty_precision': b'1()', 'value_double_dot': b'1.2.3',
    'value_leading_dot': b'.5', 'value_trailing_dot': b'1.',
    'value_unicode_digit': b'\xef\xbc\x91', 'value_two_precisions': b'1(0)(1)',
}.items():
    CASES[name] = (b'UNECE 99 ' + value + b' ZX9\n', b'error bad-value')


def make_case(data, expected):
    def test(self):
        self.assert_line(data, expected, 1 if expected.startswith(b'error ') else 0)
    return test


for name, (data, expected) in CASES.items():
    setattr(CheckTests, 'test_' + name, make_case(data, expected))


if __name__ == '__main__':
    unittest.main()
