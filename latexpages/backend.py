"""Compile LaTeX to PDF, optionally open in viewer, count PDF pages."""

from collections.abc import Callable, Sequence
import errno
import operator
import os
import platform
import re
import subprocess
import sys

from . import tools

__all__ = ['compile', 'Npages']

PLATFORM = platform.system().lower()

STARTUPINFO = None

# avoid platform.system() to work around https://github.com/python/mypy/issues/8166
if sys.platform == 'win32' or sys.platform == 'cygwin' or sys.platform == 'msys':  # pragma: no cover  # noqa: E501
    # subprocess.STARTUPINFO instance hiding the console window
    STARTUPINFO = subprocess.STARTUPINFO()
    STARTUPINFO.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    STARTUPINFO.wShowWindow = subprocess.SW_HIDE

OPTS = {'latexmk': ['-silent'],
        'texify': ['--batch', '--verbose', '--quiet'],
        'dvvips': ['-q'],
        'ps2pdf': []}


def compile(filename, *,
            dvips: bool = False,
            view: bool = False,
            engine: str | None = None,
            options=None) -> None:
    """Compile LaTeX file to PDF using either latexmk.pl or texify.exe."""
    compile_funcs = {'latexmk': latexmk_compile,
                     'texify': texify_compile,
                     None: default_compile}
    try:
        func = compile_funcs[engine]
    except KeyError:
        raise ValueError(f'unknown engine: {engine!r}') from None
    func(filename, dvips=dvips, view=view, options=options)


def no_compile(filename, *,
               dvips: bool = False,
               view: bool = False,
               options=None) -> None:
    raise NotImplementedError('platform not supported')


def latexmk_compile(filename, *,
                    dvips: bool = False,
                    view: bool = False,
                    options=None) -> None:
    """Compile LaTeX file with the latexmk perl script."""
    (compile_dir, filename) = os.path.split(filename)

    if options is None:
        options = OPTS

    cmd = ['latexmk'] + options['latexmk']
    if dvips:
        cmd += ['-dvi', '-ps', '-pdfps']
    else:
        cmd.append('-pdf')
    if view:
        cmd.append('-pv')
    cmd.append(filename)

    with tools.chdir(compile_dir):
        try:
            subprocess.call(cmd, startupinfo=STARTUPINFO)
        except OSError as e:
            if e.errno == errno.ENOENT:
                raise RuntimeError(f'failed to execute {cmd!r}, '
                                   'make sure the latexmk executable '
                                   'is on your systems\' path')
            else:
                raise


def texify_compile(filename, *,
                   dvips: bool = False,
                   view: bool = False,
                   options=None) -> None:
    """Compile LaTeX file using MikTeX's texify utility."""
    (compile_dir, filename) = os.path.split(filename)

    if options is None:
        options = OPTS

    cmd = ['texify'] + options['texify']
    if not dvips:
        cmd.append('--pdf')
    if view:
        cmd.append('--run-viewer')
    cmd.append(filename)

    kwargs = {'startupinfo': STARTUPINFO}
    with tools.chdir(compile_dir):
        try:
            subprocess.call(cmd, **kwargs)
        except OSError as e:
            if e.errno == errno.ENOENT:
                raise RuntimeError(f'failed to execute {cmd!r}, '
                                   'make sure the MikTeX executables '
                                   'are on your systems\' path')
            else:
                raise

        if dvips:
            dvips_cmd = ['dvips', '-P', 'pdf'] + options['dvips']
            dvips_cmd.append(tools.swapext(filename, 'dvi'))
            subprocess.call(dvips_cmd, **kwargs)

            ps2pdf_cmd = ['ps2pdf'] + options['ps2pdf']
            ps2pdf_cmd.append(tools.swapext(filename, 'ps'))
            subprocess.call(ps2pdf_cmd, **kwargs)


@operator.call
def default_compile(platform: str = PLATFORM):
    compile_funcs = {'darwin': latexmk_compile,
                     'linux': latexmk_compile,
                     'windows': texify_compile}
    return compile_funcs.get(platform, no_compile)


class Npages:

    check_cmd: Sequence[str]
    make_cmd: Callable[[str], Sequence[str]]
    result_pattern: bytes

    _cache = None

    @classmethod
    def get_func(cls):
        if cls._cache is not None:
            return cls._cache

        tried = []
        for subcls in cls.__subclasses__():
            try:
                subprocess.check_call(subcls.check_cmd,
                                      startupinfo=STARTUPINFO)
            except OSError as e:
                if e.errno == errno.ENOENT:
                    tried.append(subcls.check_cmd)
                else:
                    raise
            except subprocess.CalledProcessError:
                raise RuntimeError
            else:
                break
        else:
            tried_msg = ' and '.join(map(repr, tried))
            raise RuntimeError(f'failed to execute {tried_msg}, '
                               'make sure the pdfinfo or pdftk executable '
                               'is on your systems\' path')

        result = cls._cache = subcls()
        return result

    def __init__(self) -> None:
        self.pattern = re.compile(self.result_pattern,
                                  flags=re.MULTILINE | re.ASCII)

    def __call__(self, filename) -> int:
        """Return the number of pages of a PDF by asking pdfinfo/pdftk."""
        cmd = self.make_cmd(filename)
        try:
            result = subprocess.check_output(cmd,
                                             stderr=subprocess.STDOUT,
                                             startupinfo=STARTUPINFO)
        except OSError as e:
            if e.errno == errno.ENOENT:
                raise RuntimeError(f'failed to execute {cmd!r}, '
                                   'make sure the pdfinfo or pdftk executable '
                                   'is on your systems\' path')
            else:
                raise

        match = self.pattern.search(result)
        if match is None:
            raise RuntimeError
        return int(match.group(1))


class PDFInfo(Npages):

    check_cmd = ['pdfinfo', '-v']
    make_cmd = staticmethod(lambda filename: ['pdfinfo', filename])
    result_pattern = br'^Pages: +(\d+)'


class PDFTk(Npages):

    check_cmd = ['pdftk', '--version']
    make_cmd = staticmethod(lambda filename: ['pdftk', filename, 'dump_data'])
    result_pattern = br'^NumberOfPages: (\d+)'
