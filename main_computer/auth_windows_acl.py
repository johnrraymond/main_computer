"""Native Windows private DACL verification and recovery object protection.

No ACL verdict is cached. Auth callers retain their existing repair policy;
recovery callers can create protected directories and secure new files without
launching PowerShell or icacls. Every native write is independently verified.
"""
from __future__ import annotations

import os


def _exact_private_rules(control: int, rules: list[tuple[int, int, int, str]],
                         owner: str, *, directory: bool) -> bool:
    # Protected DACL, exactly three explicit access-allowed full-control ACEs.
    # Reject unknown/conditional/object/inherited ACEs, even if apparently safe.
    allowed = {owner, 'S-1-5-18', 'S-1-5-32-544'}
    flags = 3 if directory else 0  # OBJECT_INHERIT_ACE | CONTAINER_INHERIT_ACE
    return (bool(control & 0x1000) and len(rules) == len(allowed)
            and {sid for _, _, _, sid in rules} == allowed
            and all(kind == 0 and ace_flags == flags and mask == 0x1F01FF
                    for kind, ace_flags, mask, _ in rules))


def already_private(path, owner: str, *, directory: bool) -> bool:
    if os.name != 'nt':
        return False
    import ctypes as c
    from ctypes import wintypes as w

    # All pointers returned by the security descriptor are borrowed except
    # ConvertSidToStringSid's output. Free both owning allocations with LocalFree.
    api = c.WinDLL('advapi32', use_last_error=True)
    kernel = c.WinDLL('kernel32', use_last_error=True)
    ptr = c.c_void_p
    dword = w.DWORD
    local_free = kernel.LocalFree
    local_free.argtypes = [ptr]
    local_free.restype = ptr

    def bind(name, args, result=w.BOOL):
        fn = getattr(api, name)
        fn.argtypes = args
        fn.restype = result
        return fn

    get_sd = bind('GetNamedSecurityInfoW', [w.LPWSTR, c.c_int, dword,
                  c.POINTER(ptr), c.POINTER(ptr), c.POINTER(ptr),
                  c.POINTER(ptr), c.POINTER(ptr)], dword)
    get_control = bind('GetSecurityDescriptorControl', [ptr, c.POINTER(w.WORD), c.POINTER(dword)])
    get_acl = bind('GetAclInformation', [ptr, ptr, dword, c.c_int])
    get_ace = bind('GetAce', [ptr, dword, c.POINTER(ptr)])
    valid_sid = bind('IsValidSid', [ptr])
    sid_length = bind('GetLengthSid', [ptr], dword)
    sid_string = bind('ConvertSidToStringSidW', [ptr, c.POINTER(ptr)])
    class AclSize(c.Structure):
        _fields_ = [('count', dword), ('used', dword), ('free', dword)]
    class AceHeader(c.Structure):
        _fields_ = [('kind', c.c_ubyte), ('flags', c.c_ubyte), ('size', w.WORD)]

    dacl, sd = ptr(), ptr()
    try:
        # SE_FILE_OBJECT=1; DACL_SECURITY_INFORMATION=4.
        if get_sd(str(path), 1, 4, None, None, c.byref(dacl), None, c.byref(sd)) or not dacl:
            return False
        control, revision = w.WORD(), dword()
        if not get_control(sd, c.byref(control), c.byref(revision)) or not control.value & 0x1000:
            return False
        info = AclSize()
        if not get_acl(dacl, c.byref(info), c.sizeof(info), 2) or info.count != 3:
            return False
        rules = []
        for i in range(info.count):
            ace = ptr()
            if not get_ace(dacl, i, c.byref(ace)) or not ace:
                return False
            header = AceHeader.from_address(ace.value)
            if header.kind != 0 or header.size < 16:
                return False
            mask = dword.from_address(ace.value + 4).value
            sid = ptr(ace.value + 8)
            # SID has an 8-byte header followed by four bytes per subauthority.
            count = c.c_ubyte.from_address(sid.value + 1).value
            if 8 + 4 * count > header.size - 8 or not valid_sid(sid) or sid_length(sid) > header.size - 8:
                return False
            string = ptr()
            if not sid_string(sid, c.byref(string)) or not string:
                return False
            try:
                rules.append((header.kind, header.flags, mask, c.wstring_at(string)))
            finally:
                local_free(string)
        return _exact_private_rules(control.value, rules, owner, directory=directory)
    finally:
        if sd:
            local_free(sd)


def _private_sddl(owner: str, *, directory: bool) -> str:
    import re
    if not re.fullmatch(r'S-1-\d+(?:-\d+)+', owner) or owner in {'S-1-5-18', 'S-1-5-32-544'}:
        raise PermissionError('RECOVERY_INVALID_WINDOWS_OWNER_SID')
    flags = 'OICI' if directory else ''
    # Explicit protected DACL, full file control only for the current OS
    # token SID, LocalSystem and BUILTIN Administrators. No other ACEs.
    return 'D:P' + ''.join(f'(A;{flags};0x1f01ff;;;{sid})' for sid in
                           (owner, 'S-1-5-18', 'S-1-5-32-544'))


def _native_private(path, owner: str, *, directory: bool, create: bool) -> None:
    if os.name != 'nt':
        raise OSError('Windows DACL API required')
    import ctypes as c
    from ctypes import wintypes as w
    from pathlib import Path
    path = Path(path)
    if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
        raise PermissionError('RECOVERY_REFUSES_REPARSE_POINT')
    if create and not directory:
        raise ValueError('Only new directories can be created here')
    if not create and (not path.is_file() or directory or path.stat().st_nlink != 1):
        raise PermissionError('RECOVERY_PRIVATE_FILE_REQUIRED')
    api = c.WinDLL('advapi32', use_last_error=True)
    kernel = c.WinDLL('kernel32', use_last_error=True)
    ptr = c.c_void_p
    dword = w.DWORD
    local_free = kernel.LocalFree
    local_free.argtypes = [ptr]
    local_free.restype = ptr

    def bind(dll, name, args, result=w.BOOL):
        fn = getattr(dll, name)
        fn.argtypes = args
        fn.restype = result
        return fn

    convert = bind(api, 'ConvertStringSecurityDescriptorToSecurityDescriptorW',
                   [w.LPCWSTR, dword, c.POINTER(ptr), c.POINTER(dword)])
    sd = ptr()
    if not convert(_private_sddl(owner, directory=directory), 1, c.byref(sd), None):
        raise PermissionError(f'RECOVERY_ACL_DESCRIPTOR_FAILED: path={path} winerror={c.get_last_error()}')
    try:
        if create:
            # Set the DACL at creation, before any user data is written; no
            # transient directory inheriting an untrusted parent's ACL.
            class SecurityAttributes(c.Structure):
                _fields_ = [('length', dword), ('descriptor', ptr), ('inherit_handle', w.BOOL)]
            attrs = SecurityAttributes(c.sizeof(SecurityAttributes), sd, False)
            mkdir = bind(kernel, 'CreateDirectoryW', [w.LPCWSTR, c.POINTER(SecurityAttributes)])
            if not mkdir(str(path), c.byref(attrs)):
                err = c.get_last_error()
                if err in (80, 183):
                    raise FileExistsError(f'RECOVERY_PRIVATE_DIRECTORY_EXISTS: {path}')
                raise PermissionError(f'RECOVERY_ACL_CREATE_FAILED: path={path} winerror={err}')
        else:
            get_dacl = bind(api, 'GetSecurityDescriptorDacl', [ptr, c.POINTER(w.BOOL), c.POINTER(ptr), c.POINTER(w.BOOL)])
            present, defaulted, dacl = w.BOOL(), w.BOOL(), ptr()
            if not get_dacl(sd, c.byref(present), c.byref(dacl), c.byref(defaulted)) or not present.value or not dacl:
                raise PermissionError(f'RECOVERY_ACL_DESCRIPTOR_INVALID: {path}')
            set_acl = bind(api, 'SetNamedSecurityInfoW', [w.LPWSTR, c.c_int, dword, ptr, ptr, ptr, ptr], dword)
            # SE_FILE_OBJECT, DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION.
            result = set_acl(str(path), 1, 0x80000004, None, None, dacl, None)
            if result:
                raise PermissionError(f'RECOVERY_ACL_APPLY_FAILED: path={path} winerror={result}')
    finally:
        local_free(sd)
    if not already_private(path, owner, directory=directory):
        raise PermissionError(f'RECOVERY_ACL_NOT_PRIVATE: {path}')


def create_private_directory(path, owner: str) -> None:
    _native_private(path, owner, directory=True, create=True)


def protect_private_file(path, owner: str) -> None:
    _native_private(path, owner, directory=False, create=False)


def _directory_security(path, *, source=None):
    """Read or copy native owner/group and discretionary ACL, verifying ACEs."""
    if os.name != 'nt':
        raise OSError('Windows directory security API required')
    import ctypes as c
    from ctypes import wintypes as w
    from pathlib import Path
    from main_computer.bootstrap.install_root import windows_long_path
    import stat
    api = c.WinDLL('advapi32', use_last_error=True)
    ptr = c.c_void_p
    dw = w.DWORD
    def bind(name, args):
        fn = getattr(api, name)
        fn.argtypes, fn.restype = args, w.BOOL
        return fn
    get = bind('GetFileSecurityW', [w.LPCWSTR, dw, ptr, dw, c.POINTER(dw)])
    set_ = bind('SetFileSecurityW', [w.LPCWSTR, dw, ptr])
    control = bind('GetSecurityDescriptorControl', [ptr, c.POINTER(w.WORD), c.POINTER(dw)])
    get_dacl = bind('GetSecurityDescriptorDacl', [ptr, c.POINTER(w.BOOL), c.POINTER(ptr), c.POINTER(w.BOOL)])
    get_owner = bind('GetSecurityDescriptorOwner', [ptr, c.POINTER(ptr), c.POINTER(w.BOOL)])
    get_group = bind('GetSecurityDescriptorGroup', [ptr, c.POINTER(ptr), c.POINTER(w.BOOL)])
    get_ace = bind('GetAce', [ptr, dw, c.POINTER(ptr)])
    get_info = bind('GetAclInformation', [ptr, ptr, dw, c.c_int])
    valid_sid = bind('IsValidSid', [ptr])
    sid_length = api.GetLengthSid
    sid_length.argtypes, sid_length.restype = [ptr], dw
    class AclSize(c.Structure):
        _fields_ = [('count', dw), ('used', dw), ('free', dw)]
    def fail(operation, p):
        error = c.get_last_error()
        raise PermissionError(f'UPGRADE_DIRECTORY_ACL_COPY_FAILED: operation={operation} path={p} winerror={error} detail={c.FormatError(error).strip()}')
    def read(p):
        native = windows_long_path(p)
        st = os.lstat(native)
        if not stat.S_ISDIR(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
            raise PermissionError(f'UPGRADE_DIRECTORY_ACL_UNSAFE_PATH: {p}')
        size = dw()
        if get(native, 7, None, 0, c.byref(size)) or c.get_last_error() != 122 or not size.value:
            fail('query-size', p)
        buf = c.create_string_buffer(size.value)
        if not get(native, 7, buf, size.value, c.byref(size)):
            fail('read', p)
        flags, revision = w.WORD(), dw()
        if not control(buf, c.byref(flags), c.byref(revision)):
            fail('read-control', p)
        present, defaulted, acl = w.BOOL(), w.BOOL(), ptr()
        if not get_dacl(buf, c.byref(present), c.byref(acl), c.byref(defaulted)):
            fail('read-dacl', p)
        if not present.value or not acl:
            raise PermissionError(f'UPGRADE_DIRECTORY_ACL_NULL_OR_ABSENT: {p}')
        info = AclSize()
        if not get_info(acl, c.byref(info), c.sizeof(info), 2):
            fail('read-ace-count', p)
        aces = []
        for i in range(info.count):
            ace = ptr()
            if not get_ace(acl, i, c.byref(ace)) or not ace:
                fail('read-ace', p)
            length = w.WORD.from_address(ace.value + 2).value
            if length < 4 or length > info.used:
                raise PermissionError(f'UPGRADE_DIRECTORY_ACL_INVALID_ACE: {p} index={i}')
            aces.append(c.string_at(ace, length))
        def sid(fn, name):
            value = ptr()
            if not fn(buf, c.byref(value), c.byref(defaulted)) or not value or not valid_sid(value):
                fail(name, p)
            return c.string_at(value, sid_length(value))
        return buf, (sid(get_owner, 'read-owner'), sid(get_group, 'read-group'),
                     bool(flags.value & 0x1000), tuple(aces))
    if source is None:
        return read(path)[1]
    descriptor, expected = read(source)
    _, before = read(path)
    if before != expected:
        # Copy source descriptor without reconstructing or broadening its rules.
        # Only request owner/group writes if they actually differ.
        mask = 4 | (1 if before[0] != expected[0] else 0) | (2 if before[1] != expected[1] else 0)
        if not set_(windows_long_path(path), mask, descriptor):
            fail('apply', path)
    _, observed = read(path)
    if expected != observed:
        raise PermissionError(f'UPGRADE_DIRECTORY_ACL_VERIFY_FAILED: source={source} destination={path} '
                              f'expected_protected={expected[2]} observed_protected={observed[2]} '
                              f'expected_aces={len(expected[3])} observed_aces={len(observed[3])} '
                              f'owner_match={expected[0]==observed[0]} group_match={expected[1]==observed[1]}')


def directory_security_signature(path):
    return _directory_security(path)


def copy_directory_security(source, destination):
    _directory_security(destination, source=source)
