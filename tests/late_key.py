#!/usr/bin/env python3
"""Test Neovim key recovery against a private delayed Unix socket."""
import json
import os
from pathlib import Path
import socket
import subprocess as sp
import tempfile
import threading
import time


def transport(folder, source, delay, expect):
    (folder / 'frontend.log').unlink(missing_ok=True)
    endpoint = folder / 'test.sock'
    endpoint.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(endpoint))
    server.listen()
    server.settimeout(8)
    seen = []

    def serve():
        try:
            with server.accept()[0] as c, c.makefile('rb') as f:
                c.settimeout(8)
                for line in f:
                    req = json.loads(line)
                    response = dict(id=req['id'], ok=True, protocol=3, maintenance=False)
                    if req['type'] == 'key':
                        seen.append(chr(req['keycode']))
                        if len(seen) == 4:
                            time.sleep(delay)
                        response.update(input=''.join(seen), composing=True, accepted=True)
                    c.sendall((json.dumps(response) + '\n').encode())
        except OSError:
            pass
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    script = folder / 'driver.vim'
    script.write_text("""
set nomore
execute 'set rtp^=' . fnameescape($TEST_PLUGIN)
let g:im_unix_socket = $TEST_SOCKET
let g:im_rime_bin = '/bin/false'
let s:state = im#state#get()
let s:state.started = 1
call im#rime#start()
if wait(4000, {-> im#state#get().ready}, 10) != 0
  cquit 21
endif
for s:k in split('wenj', '\\zs')
  let s:r = im#rime#key(char2nr(s:k), 0)
endfor
if $EXPECTED ==# 'late'
  if s:r.input !=# 'wenj' || !s:state.ready || im#rime#key(105, 0).input !=# 'wenji'
    cquit 22
  endif
elseif s:state.ready || !empty(s:r.input) || !get(s:r,'transport_failed',0)
  cquit 23
endif
call im#rime#stop()
if $EXPECTED ==# 'hard'
  let s:state.started = 0
  call setline(1, 'wen!')
  let s:state.boundary = 1
  let s:state.preedit = 'wen'
  let s:state.preedit_len = 3
  call cursor(1, 4)
  call feedkeys("i\\<Cmd>call im#engine#key(106, 0, 'j')\\<CR>\\<Esc>", 'nxt')
  if getline(1) !=# 'wenj!'
    cquit 24
  endif
endif
qa!
""")
    env = dict(os.environ, TEST_PLUGIN=str(source), TEST_SOCKET=str(endpoint),
               EXPECTED=expect, RIME_LOG=str(folder / 'frontend.log'), HOME=str(folder))
    try:
        sp.run(['nvim', '--headless', '-n', '-i', 'NONE', '-u', 'NONE', '-S', script],
               env=env, timeout=12, check=True)
        thread.join(3)
        expected_keys = 'wenji' if expect == 'late' else 'wenj'
        if ''.join(seen) != expected_keys:
            raise AssertionError('Duplicate or missing key')
        log = (folder / 'frontend.log').read_text()
        if 'Slow key id=' not in log or ('reply=1' if expect == 'late' else 'reply=0') not in log:
            raise AssertionError('Missing slow key diagnostics')
    finally:
        server.close()
    print('[PASS]', expect, delay, 'seconds', flush=True)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="rime-key-") as tmp:
        transport(Path(tmp), root, 0.97, "late")
        transport(Path(tmp), root, 1.95, "hard")
