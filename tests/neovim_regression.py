#!/usr/bin/env python3
"""Isolated regression tests for the Neovim transport and candidate menu.

Run from any directory: python3 tests/neovim_regression.py
No real Rime daemon or user data is used.
"""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time

def self_test(transport, frontend):
    """Validate the fix in the user's Neovim with an isolated fake backend."""
    nvim = shutil.which("nvim")
    if not nvim:
        raise ValueError("Neovim is required for the pre-installation self-test.")
    with tempfile.TemporaryDirectory(prefix="rime-fix-") as folder:
        base = Path(folder)
        autoload = base / "autoload/im"
        autoload.mkdir(parents=True)
        (autoload / "rime.vim").write_bytes(transport)
        (base / "autoload/im.vim").write_bytes(frontend)
        (autoload / "state.vim").write_text(
            "let s:state = {'started': 1, 'ready': 0}\n"
            "function! im#state#get() abort\n"
            "  return s:state\nendfunction\n")
        endpoint = base / "test.sock"
        stop = threading.Event()
        errors = []
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(endpoint))
            listener.listen(4)
            listener.settimeout(0.1)

            def send(client, obj):
                data = (json.dumps(obj) + "\n").encode()
                mid = len(data) // 2
                client.sendall(data[:mid])
                time.sleep(0.035)
                client.sendall(data[mid:])

            def server():
                while not stop.is_set():
                    try:
                        client, _ = listener.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        return
                    with client:
                        client.settimeout(8)
                        try:
                            send(client, {"id": 0, "type": "ready", "ok": True})
                            with client.makefile("rb") as stream:
                                while not stop.is_set():
                                    line = stream.readline()
                                    if not line:
                                        break
                                    req = json.loads(line)
                                    reply = {"id": req["id"], "ok": True}
                                    if req["type"] == "ping":
                                        reply.update(protocol=3, maintenance=False)
                                    elif req["type"] == "warmup":
                                        time.sleep(1.2)
                                    elif req["type"] == "slow_test":
                                        time.sleep(1.0)
                                    send(client, reply)
                        except (BrokenPipeError, ConnectionResetError, socket.timeout):
                            pass
                        except Exception as exc:
                            errors.append(str(exc))
                            return

            thread = threading.Thread(target=server, daemon=True)
            thread.start()

            def quote(path):
                return "'" + str(path).replace("'", "''") + "'"

            script = base / "test.vim"
            script.write_text(
                "execute 'set runtimepath^=' . fnameescape(" + quote(base) + ")\n"
                "runtime autoload/im.vim\n"
                "let g:im_unix_socket = " + quote(endpoint) + "\n"
                "let g:im_log_file = " + quote(base / "test.log") + "\n"
                "let g:im_rime_bin = '/usr/bin/false'\n"
                "let g:im_connect_timeout_ms = 7000\n"
                + r"""
let g:ready_events = 0
autocmd User RimeIMReady let g:ready_events += 1
call im#rime#init()
let start = reltime()
call im#rime#start()
call assert_true(reltimefloat(reltime(start)) < 0.5, 'start must not block')
sleep 200m
call assert_equal(0, im#state#get().ready, 'no readiness before warmup')
call assert_equal(0, wait(6500, {-> im#state#get().ready}, 10), 'slow warmup must finish')
call assert_equal(1, g:ready_events, 'only one readiness event')
let response = im#rime#call({'type': 'fast_test'}, 800)
call assert_equal(v:true, get(response, 'ok', v:false), 'fragmented response')
let start = reltime()
let response = im#rime#call({'type': 'slow_test'}, 150)
call assert_equal(v:null, response, 'request timeout')
call assert_true(reltimefloat(reltime(start)) < 0.6, 'reconnect must not block')
call assert_equal(0, wait(6500, {-> im#state#get().ready}, 10), 'reconnect and warmup')
call assert_equal(2, g:ready_events, 'one readiness event after reconnect')
let response = im#rime#call({'type': 'fast_test'}, 800)
call assert_equal(v:true, get(response, 'ok', v:false), 'new channel works')
call im#rime#stop()
if !empty(v:errmsg)
  call add(v:errors, v:errmsg)
endif
if !empty(v:errors)
"""
                + "  call writefile(v:errors, " + quote(base / "errors.txt") + ")\n"
                "  cquit\nendif\nqa!\n", encoding="utf-8")
            try:
                result = subprocess.run(
                    [nvim, "--headless", "-u", "NONE", "--noplugin",
                     "-i", "NONE", "-n", "-S", str(script)],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, timeout=22)
                if result.returncode or errors:
                    detail = base / "errors.txt"
                    raise ValueError("Transport self-test failed; no changes applied.\n" +
                                     result.stdout[-3000:] + "\n" +
                                     (detail.read_text() if detail.exists() else "") +
                                     "\n".join(errors))
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Transport self-test timed out; no changes applied.") from exc
            finally:
                stop.set()
                thread.join(timeout=2)
    print("[OK] Neovim transport self-test: slow warmup, fragmented responses, reconnect.")

def candidate_self_test(view, engine):
    """Test both mapped Rime navigation and native popup navigation."""
    nvim = shutil.which("nvim")
    if not nvim:
        raise ValueError("Neovim is required for the candidate selection self-test.")
    with tempfile.TemporaryDirectory(prefix="rime-candidate-test-") as folder:
        base = Path(folder)
        autoload = base / "autoload/im"
        autoload.mkdir(parents=True)
        (autoload / "view.vim").write_bytes(view)
        (autoload / "engine.vim").write_bytes(engine)
        stubs = {
            "state": r"""
let s:state = {}
function! im#state#get() abort
  return s:state
endfunction
function! im#state#reset_frontend() abort
  let s:state = {'boundary': -1, 'vpad': 0, 'preedit': '', 'preedit_len': 0}
  call im#view#reset_cache()
endfunction
function! im#state#sync_notifications(ctx) abort
  return {}
endfunction
function! im#state#emit(ctx) abort
endfunction
function! im#state#reset_backend() abort
  return {}
endfunction
""",
            "replace": "function! im#replace#active() abort\n  return 0\nendfunction\n",
            "snip": r"""
function! im#snip#active() abort
  return 0
endfunction
function! im#snip#switch_inline_ascii(input) abort
  return {}
endfunction
function! im#snip#takeover(input, ctx) abort
  return 0
endfunction
""",
            "keycode": r"""
function! im#keycode#keycodes() abort
  return {'Down': 65364, 'Up': 65362}
endfunction
""",
            "rime": r"""
function! im#rime#key(key, mask) abort
  if a:key == 65364
    let g:idx = min([len(g:words)-1, g:idx+1])
  elseif a:key == 65362
    let g:idx = max([0, g:idx-1])
  elseif a:key == 32 || a:key == 91 || a:key == 93 || (a:key >= 49 && a:key <= 57)
    let word = g:words[a:key >= 49 && a:key <= 57 ? a:key-49 : g:idx]
    let word = a:key == 91 ? strcharpart(word,0,1) : a:key == 93 ? strcharpart(word,strchars(word)-1,1) : word
    return {'accepted': 1, 'composing': 0, 'committed': word}
  endif
  return {'accepted': 1, 'composing': 1, 'input': 'ae', 'preedit': 'ae',
        \ 'cursor_pos': 2, 'sel_start': 0, 'sel_end': 2,
        \ 'highlighted_candidate_index': g:idx, 'candidates': map(copy(g:words), "{'word': v:val, 'comment': ''}")}
endfunction
""",
        }
        for name, source in stubs.items():
            (autoload / (name + ".vim")).write_text(source, encoding="utf-8")
        script = base / "test.vim"
        quote = lambda path: "'" + str(path).replace("'", "''") + "'"
        script.write_text("execute 'set runtimepath^=' . fnameescape(" + quote(base) + ")\n" + r"""
set encoding=utf-8 completeopt=menuone,noinsert
set shortmess+=c
set lines=24 columns=80
let g:im_underline_disable = 1
let g:words = ['艾尔','按而','挨饿','埃尔','AE86']
function! TestBegin() abort
  let g:idx = 0
  call im#state#reset_frontend()
  let state = im#state#get()
  let state.boundary = col('.')
  call im#view#render(im#rime#key(97, 0))
endfunction
function! TestPreview(index) abort
  call assert_equal('左ae尾', getline('.'), 'preview must not alter the text')
  call assert_equal(a:index, get(complete_info(['selected']), 'selected', -1), 'popup selection')
endfunction
inoremap <F2> <Cmd>call TestBegin()<CR>
inoremap <C-n> <Cmd>call im#engine#key(65364,0,'')<CR>
inoremap <C-p> <Cmd>call im#engine#key(65362,0,'')<CR>
inoremap <F3> <C-n>
inoremap <F4> <C-p>
inoremap <F5> <Cmd>call TestPreview(3)<CR>
inoremap <F6> <Cmd>call TestPreview(2)<CR>
inoremap <Space> <Cmd>call im#engine#key(32,0,'')<CR>
inoremap [ <Cmd>call im#engine#key(91,0,'')<CR>
inoremap ] <Cmd>call im#engine#key(93,0,'')<CR>
inoremap 4 <Cmd>call im#engine#key(52,0,'')<CR>
function! TestCase(keys, expected) abort
  call setline(1, '左尾')
  call cursor(1,1)
  call feedkeys("a\<F2>" . a:keys . "\<Esc>", 'xt')
  call assert_equal('左' . a:expected . '尾', getline(1), 'commit')
endfunction
call TestCase("\<C-n>\<C-n>\<C-n>\<F5> ", '埃尔')
call TestCase("\<C-n>\<C-n>\<C-n>\<C-p>\<F6>[", '挨')
call TestCase("\<C-n>\<C-n>\<C-n>]", '尔')
call TestCase("\<F3>\<F3>\<F3>\<F5> ", '埃尔')
call TestCase("\<F3>\<F3>\<F3>\<F4>\<F6>[", '挨')
call TestCase("\<F3>\<F3>\<F3>]", '尔')
call TestCase("4", '埃尔')
let g:words = ['爱','按','矮','埃']
call TestCase("\<C-n>\<C-n> ", '矮')
call TestCase("\<F3>\<F3> ", '矮')
if !empty(v:errmsg)
  call add(v:errors, v:errmsg)
endif
if !empty(v:errors)
""" + "  call writefile(v:errors, " + quote(base / "errors.txt") + ")\n"
            "  cquit\nendif\nqa!\n", encoding="utf-8")
        try:
            result = subprocess.run(
                [nvim, "--headless", "-u", "NONE", "--noplugin", "-i", "NONE",
                 "-n", "-S", str(script)], stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, timeout=15)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Candidate selection self-test timed out; no changes applied.") from exc
        if result.returncode:
            detail = base / "errors.txt"
            raise ValueError("Candidate selection self-test failed; no changes applied.\n" +
                             result.stdout[-3000:] + "\n" +
                             (detail.read_text() if detail.exists() else ""))
    print("[OK] Candidate selection self-test: navigation, Space, brackets, and digits.")

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    def read(relative):
        return (root / relative).read_bytes()
    candidate_self_test(read("autoload/im/view.vim"), read("autoload/im/engine.vim"))
    self_test(read("autoload/im/rime.vim"), read("autoload/im.vim"))
