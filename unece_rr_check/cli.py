"""Command-line checker for one UNECE presentation line."""

import os
import stat
import sys


def read_file(path):
    try:
        if stat.S_ISLNK(os.lstat(path).st_mode):
            return None, 'symlink'
        fd = os.open(path, os.O_RDONLY)
        try:
            chunks = []
            remaining = 65537
            while remaining:
                chunk = os.read(fd, remaining)
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            data = b''.join(chunks)
        finally:
            os.close(fd)
    except OSError:
        return None, 'unreadable'
    if len(data) > 65536:
        return None, 'too-large'
    return data, None


def split_line(data):
    if data.endswith(b'\n'):
        data = data[:-1]
    if any((byte < 32 and byte != 9) or byte == 127 for byte in data):
        return None
    tokens = []
    token = bytearray()
    quoted = False
    active = False
    bad_paren = False
    i = 0
    while i < len(data):
        byte = data[i]
        if quoted:
            token.append(byte)
            if byte == 92 and i + 1 < len(data):
                i += 1
                token.append(data[i])
            elif byte == 34:
                quoted = False
        elif byte == 59:
            break
        elif byte in (32, 9):
            if active:
                tokens.append(bytes(token))
                token.clear()
                active = False
        else:
            if byte in (40, 41) and len(tokens) != 2:
                bad_paren = True
            if not active and byte == 34:
                quoted = True
            token.append(byte)
            active = True
        i += 1
    if active:
        tokens.append(bytes(token))
    if bad_paren or not tokens:
        return None
    # Parentheses inside quoted tokens are permitted only in token five.
    for index, item in enumerate(tokens):
        if index not in (2, 4) and (b'(' in item or b')' in item):
            return None
    return tokens


def posnum(value):
    parts = value.split(b'.')
    if len(parts) > 2 or not parts[0]:
        return False
    integer = parts[0]
    if integer != b'0' and not (49 <= integer[0] <= 57 and all(48 <= c <= 57 for c in integer)):
        return False
    if len(parts) == 1:
        return integer != b'0'
    fraction = parts[1]
    return bool(fraction) and all(48 <= c <= 57 for c in fraction) and 49 <= fraction[-1] <= 57


def valid_value(value):
    if value in (b'-', b'?'):
        return True
    if b'(' in value or b')' in value:
        if value.count(b'(') != 1 or value.count(b')') != 1 or not value.endswith(b')'):
            return False
        core, precision = value[:-1].split(b'(')
        if precision not in (b'0', b'?') and not posnum(precision):
            return False
    else:
        core = value
    return core == b'0' or posnum(core[1:] if core.startswith(b'-') else core)


def descriptor(token):
    if not token.startswith(b'"'):
        return None, 'bad-string'
    i = 1
    while i < len(token):
        if token[i] == 92:
            i += 2
        elif token[i] == 34:
            break
        else:
            i += 1
    if i != len(token) - 1 or token[i] != 34:
        return None, 'bad-string'
    end = i
    decoded = bytearray()
    i = 1
    while i < end:
        byte = token[i]
        if byte != 92:
            decoded.append(byte)
            i += 1
        elif 48 <= token[i + 1] <= 57:
            digits = token[i + 1:i + 4]
            if len(digits) != 3 or not all(48 <= c <= 57 for c in digits) or int(digits) > 255:
                return None, 'bad-escape'
            decoded.append(int(digits))
            i += 4
        else:
            decoded.append(token[i + 1])
            i += 2
    result = bytearray(b'"')
    for byte in decoded:
        if byte in (34, 92):
            result.extend((92, byte))
        elif 32 <= byte <= 126:
            result.append(byte)
        else:
            result.extend(('\\%03d' % byte).encode('ascii'))
    result.append(34)
    return bytes(result), None


def check(data):
    tokens = split_line(data)
    if tokens is None:
        return b'error bad-shape', 1
    if tokens[0].lower() != b'unece':
        return b'error bad-type', 1
    if len(tokens) not in (4, 5):
        return b'error bad-shape', 1
    rec, value, code = tokens[1:4]
    if any(not 33 <= c <= 126 or c == 34 for part in (rec, code) for c in part):
        return b'error bad-token', 1
    if any(len(part) > 255 for part in (rec, value, code)):
        return b'error bad-length', 1
    if not valid_value(value):
        return b'error bad-value', 1
    output = b' '.join((b'unece', rec, value, code))
    if len(tokens) == 5:
        text, error = descriptor(tokens[4])
        if error:
            return b'error ' + error.encode('ascii'), 1
        output += b' ' + text
    return output, 0


def main():
    args = sys.argv[1:]
    if len(args) == 1 and args[0] in ('-h', '--help'):
        sys.stdout.write('unece-rr-check: check one saved UNECE line\n')
        return 0
    if len(args) != 1 or args[0].startswith('-') or '\n' in args[0]:
        sys.stderr.write('usage: unece-rr-check <file>\n')
        return 2
    data, error = read_file(args[0])
    if error:
        output, status = b'error ' + error.encode('ascii'), 1
    else:
        output, status = check(data)
    sys.stdout.buffer.write(output + b'\n')
    return status


if __name__ == '__main__':
    sys.exit(main())
