"""Repositório opcional de documentos em pasta local ou compartilhamento montado.

Usa a identidade do sistema operacional; não recebe senhas de rede. Metadados não
executam arquivos e não comprovam identidade fiscal nem significado financeiro.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat

from .contracts import ConnectorContext, ConnectorError, HealthStatus, RepositoryPage, RepositoryResource
from .validation import require_permission

MAX_DOCUMENT_BYTES = 64 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 20000
DOCUMENT_SUFFIXES = frozenset({'.pdf','.xml','.csv','.ofx','.txt','.json','.xlsx','.xls','.docx','.ods','.png','.jpg','.jpeg','.tif','.tiff'})
_RESERVED = {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}


def relative_parts(value: str, *, root_allowed: bool = False) -> tuple[str, ...]:
    if root_allowed and value == '':
        return ()
    if not isinstance(value,str) or not 1 <= len(value) <= 1024 or '\\' in value or value.startswith('/'):
        raise ConnectorError(code='INVALID_REPOSITORY_PATH')
    parts=value.split('/')
    if any(not p or p.startswith('.') or p.endswith(('.',' ')) or p.split('.')[0].upper() in _RESERVED
           or any(ord(c)<32 or c in '<>:"|?*' for c in p) for p in parts):
        raise ConnectorError(code='INVALID_REPOSITORY_PATH')
    return tuple(parts)


def is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,'st_file_attributes',0)&0x400)


def file_version(info: os.stat_result) -> str:
    # DirEntry.stat on Windows omits inode/device; the version is metadata, not a content hash.
    return hashlib.sha256(f'stat-v1:{info.st_size}:{info.st_mtime_ns}'.encode()).hexdigest()


@dataclass(frozen=True)
class DirectoryPage:
    folders: tuple[dict, ...]
    resources: RepositoryPage
    folder_id: str
    parent_id: str | None


class FilesystemDocumentRepository:
    def __init__(self, root: Path, *, organization_id: str, repository_id: str, instance_id: str,
                 root_identity: tuple[int,int] | None = None, page_size: int = 100):
        if type(page_size) is not int or not 1 <= page_size <= 200:
            raise ConnectorError(code='INVALID_REPOSITORY_PAGE_SIZE')
        try:
            self.root=Path(root).resolve(strict=True)
            info=self.root.lstat()
        except OSError:
            raise ConnectorError(code='REPOSITORY_UNAVAILABLE',retryable=True) from None
        if not stat.S_ISDIR(info.st_mode) or is_link(info):
            raise ConnectorError(code='REPOSITORY_DIRECTORY_REQUIRED')
        self.identity=root_identity or (info.st_dev,info.st_ino)
        if self.identity != (info.st_dev,info.st_ino):
            raise ConnectorError(code='REPOSITORY_ROOT_CHANGED')
        self.repository_id,self.instance_id,self.page_size=repository_id,instance_id,page_size
        self.organization_id=organization_id

    def _authorize(self, context: ConnectorContext, permission: str):
        require_permission(context,permission)
        if context.organization_id != self.organization_id or context.instance_id != self.instance_id:
            raise ConnectorError(code='REPOSITORY_INSTANCE_MISMATCH')
        try:
            info=self.root.lstat()
        except OSError:
            raise ConnectorError(code='REPOSITORY_UNAVAILABLE',retryable=True) from None
        if is_link(info) or self.identity != (info.st_dev,info.st_ino):
            raise ConnectorError(code='REPOSITORY_ROOT_CHANGED')

    def _path(self, resource_id: str, *, root_allowed: bool = False) -> Path:
        parts=relative_parts(resource_id,root_allowed=root_allowed)
        candidate=self.root
        try:
            for part in parts:
                candidate=candidate/part
                if is_link(candidate.lstat()):
                    raise ConnectorError(code='REPOSITORY_LINK_BLOCKED')
            if not candidate.resolve(strict=True).is_relative_to(self.root):
                raise ConnectorError(code='REPOSITORY_PATH_ESCAPE')
            return candidate
        except OSError:
            raise ConnectorError(code='REPOSITORY_RESOURCE_UNAVAILABLE',retryable=True) from None

    def test_connection(self, context: ConnectorContext) -> HealthStatus:
        self._authorize(context,'documents.browse')
        try:
            with os.scandir(self.root):
                pass
        except OSError:
            raise ConnectorError(code='REPOSITORY_UNAVAILABLE',retryable=True) from None
        return HealthStatus(status='available',code='FILESYSTEM_METADATA_AVAILABLE')

    def health(self, context: ConnectorContext) -> HealthStatus:
        return self.test_connection(context)

    def list_directory(self, context: ConnectorContext, *, folder_id: str = '', cursor: str | None = None) -> DirectoryPage:
        self._authorize(context,'documents.browse')
        folder=self._path(folder_id,root_allowed=True)
        if not folder.is_dir():
            raise ConnectorError(code='REPOSITORY_DIRECTORY_REQUIRED')
        try:
            entries=[]
            with os.scandir(folder) as listing:
                for index,entry in enumerate(listing):
                    if index>=MAX_DIRECTORY_ENTRIES:
                        raise ConnectorError(code='REPOSITORY_DIRECTORY_LIMIT_EXCEEDED')
                    info=entry.stat(follow_symlinks=False)
                    if is_link(info):
                        continue
                    rel=(PurePosixPath(folder_id)/entry.name).as_posix()
                    try:
                        relative_parts(rel)
                    except ConnectorError:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        entries.append(('folder',entry.name,rel,info))
                    elif stat.S_ISREG(info.st_mode) and not entry.name.startswith('.') and Path(entry.name).suffix.lower() in DOCUMENT_SUFFIXES:
                        entries.append(('file',entry.name,rel,info))
            entries.sort(key=lambda row:(row[0]!='folder',row[1].casefold(),row[1]))
            self._authorize(context,'documents.browse')
            listing_version=hashlib.sha256(json.dumps([folder_id,[(r[0],r[2],file_version(r[3])) for r in entries]],ensure_ascii=False).encode()).hexdigest()
            offset=0
            if cursor is not None:
                parts=cursor.split(':') if isinstance(cursor,str) and len(cursor)<=80 else []
                if len(parts)!=2 or len(parts[0])!=64 or not parts[1].isascii() or not parts[1].isdigit():
                    raise ConnectorError(code='INVALID_REPOSITORY_CURSOR')
                if parts[0]!=listing_version:
                    raise ConnectorError(code='REPOSITORY_LISTING_CHANGED',retryable=True)
                offset=int(parts[1])
        except OSError:
            raise ConnectorError(code='REPOSITORY_DIRECTORY_UNAVAILABLE',retryable=True) from None
        selected=entries[offset:offset+self.page_size]
        folders=tuple({'id':r[2],'name':r[1]} for r in selected if r[0]=='folder')
        resources=tuple(RepositoryResource(repository_id=self.repository_id,resource_id=r[2],name=r[1],size=r[3].st_size,
                                            version=file_version(r[3]),etag=file_version(r[3])) for r in selected if r[0]=='file')
        next_cursor=listing_version+':'+str(offset+self.page_size) if offset+self.page_size<len(entries) else None
        parent=PurePosixPath(folder_id).parent.as_posix() if folder_id else None
        return DirectoryPage(folders,RepositoryPage(resources=resources,next_cursor=next_cursor,delta_cursor=listing_version),folder_id,'' if parent=='.' else parent)

    def browse(self, context: ConnectorContext, *, folder_id: str | None, cursor: str | None) -> RepositoryPage:
        return self.list_directory(context,folder_id=folder_id or '',cursor=cursor).resources

    @contextmanager
    def _open(self, resource_id: str):
        path=self._path(resource_id)
        if path.suffix.lower() not in DOCUMENT_SUFFIXES or path.name.startswith('.'):
            raise ConnectorError(code='REPOSITORY_DOCUMENT_TYPE_BLOCKED')
        expected=path.lstat()
        if expected.st_nlink>1:
            raise ConnectorError(code='REPOSITORY_LINK_BLOCKED')
        if not stat.S_ISREG(expected.st_mode) or expected.st_size>MAX_DOCUMENT_BYTES:
            raise ConnectorError(code='REPOSITORY_DOCUMENT_LIMIT_EXCEEDED')
        flags=os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)
        descriptor=os.open(path,flags)
        try:
            current=os.fstat(descriptor)
            if current.st_nlink>1:
                raise ConnectorError(code='REPOSITORY_LINK_BLOCKED')
            if file_version(current)!=file_version(expected) or (current.st_dev,current.st_ino)!=(expected.st_dev,expected.st_ino):
                raise ConnectorError(code='REPOSITORY_SOURCE_CHANGED')
            if os.name=='nt':
                import ctypes
                from ctypes import wintypes
                import msvcrt
                get_path=ctypes.WinDLL('kernel32',use_last_error=True).GetFinalPathNameByHandleW
                get_path.argtypes=[wintypes.HANDLE,wintypes.LPWSTR,wintypes.DWORD,wintypes.DWORD]
                get_path.restype=wintypes.DWORD
                buffer=ctypes.create_unicode_buffer(32768)
                count=get_path(msvcrt.get_osfhandle(descriptor),buffer,len(buffer),0)
                if not 0<count<len(buffer):
                    raise ConnectorError(code='REPOSITORY_HANDLE_UNVERIFIED')
                resolved=buffer.value
                if resolved.startswith('\\\\?\\UNC\\'):
                    resolved='\\\\'+resolved[8:]
                elif resolved.startswith('\\\\?\\'):
                    resolved=resolved[4:]
                actual=Path(resolved)
            elif Path('/proc/self/fd').is_dir():
                actual=Path(os.readlink(f'/proc/self/fd/{descriptor}'))
            else:
                raise ConnectorError(code='REPOSITORY_HANDLE_VERIFICATION_UNAVAILABLE')
            if not actual.is_relative_to(self.root) or actual != path:
                raise ConnectorError(code='REPOSITORY_PATH_ESCAPE')
            root_info=self.root.lstat()
            if is_link(root_info) or self.identity!=(root_info.st_dev,root_info.st_ino):
                raise ConnectorError(code='REPOSITORY_ROOT_CHANGED')
            with os.fdopen(descriptor,'rb',closefd=False) as stream:
                yield stream,current
        finally:
            os.close(descriptor)

    def download(self, context: ConnectorContext, resource_id: str, *, expected_etag: str | None) -> bytes:
        self._authorize(context,'documents.read')
        if not isinstance(expected_etag,str) or len(expected_etag)!=64:
            raise ConnectorError(code='REPOSITORY_SOURCE_VERSION_REQUIRED')
        try:
            with self._open(resource_id) as (stream,before):
                if expected_etag!=file_version(before):
                    raise ConnectorError(code='REPOSITORY_SOURCE_CHANGED')
                chunks,total=[],0
                while block:=stream.read(256*1024):
                    total+=len(block)
                    if total>MAX_DOCUMENT_BYTES:
                        raise ConnectorError(code='REPOSITORY_DOCUMENT_LIMIT_EXCEEDED')
                    chunks.append(block)
                if file_version(os.fstat(stream.fileno()))!=file_version(before) or total!=before.st_size:
                    raise ConnectorError(code='REPOSITORY_SOURCE_CHANGED')
                return b''.join(chunks)
        except OSError:
            raise ConnectorError(code='REPOSITORY_READ_FAILED',retryable=True) from None
