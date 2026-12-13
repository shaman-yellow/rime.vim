function! im#engine#key(keycode, mask, ...) abort"{{{
  let state = im#state#get()

  if has('nvim') && a:mask == 0 && index([32, 91, 93, 65362, 65364], a:keycode) >= 0
        \ && !im#snip#active()
    let [from, target] = im#view#selection()
    if from >= 0 && from != target
      let kc = im#keycode#keycodes()
      let step = target > from ? 1 : -1
      let move_key = step > 0 ? kc.Down : kc.Up
      for i in range(abs(target - from))
        let moved = im#rime#key(move_key, 0)
        let from += step
        if !get(moved, 'composing', 0)
          return
        endif
        if get(moved, 'highlighted_candidate_index', -1) != from
          call im#view#render(moved)
          return
        endif
      endfor
    endif
  endif
  let ctx = im#rime#key(a:keycode, a:mask)
  let fallback = a:0 ? a:1 : im#keysym#decode(a:keycode, a:mask)

  " Never replace a visible composition with an empty transport error.
  " Leave the existing bytes in place. Never resend a possibly committed key.
  if has('nvim') && get(ctx, 'transport_failed', 0) && mode() ==# 'i'
        \ && state.boundary > 0 && state.preedit_len > 0
        \ && strpart(getline('.'), state.boundary - 1, state.preedit_len) ==# state.preedit
    call cursor(line('.'), state.boundary + state.preedit_len)
    call complete(col('.'), [])
    call im#view#clean_hl()
    call im#state#reset_frontend()
    if !empty(fallback)
      call feedkeys(fallback, 'ni')
    endif
    return
  endif
  call im#state#emit(im#state#sync_notifications(ctx))

  let input = get(ctx, 'input', '')
  let raw_ctx = im#snip#switch_inline_ascii(input)
  if !empty(raw_ctx)
    let ctx = raw_ctx
    call im#state#emit(im#state#sync_notifications(ctx))
  endif

  if im#snip#takeover(input, ctx)
    return
  endif

  " librime reject 上屏
  if !ctx.accepted && !ctx.composing
    call im#view#commit_text(get(ctx, 'committed', ''))
    call im#view#clean_hl()
    call im#state#reset_frontend()
    call im#state#emit(im#state#reset_backend())
    let state.last_fallback = fallback
    silent! doautocmd User RimeIMCommit
    if !empty(fallback)
      call feedkeys(fallback, 'ni')
    endif
    return
  endif
  " 组词结束上屏
  let committed = get(ctx, 'committed', '')
  if !empty(committed) || !ctx.composing
    call im#view#commit_text(committed)
    call im#view#clean_hl()
    call im#state#reset_frontend()
    if ctx.composing
      call im#state#emit(im#state#reset_backend())
    endif
    silent! doautocmd User RimeIMCommit
    return
  endif
  " composing waiting input
  call im#view#render(ctx)
endfunction"}}}

function! im#engine#reset() abort"{{{
  if im#snip#active()
    call im#snip#deactivate()
  endif
  if !im#state#composing()
    call im#replace#reset()
    return
  endif

  if im#replace#active()
    " R/gR：丢弃 preedit 并还原被覆盖的原文（覆盖渲染，上屏会吃掉原文）
    call im#view#clean_hl()
    call im#replace#discard()
    call im#state#reset_frontend()
    call im#state#emit(im#state#reset_backend())
  else
    let ctx = im#rime#cancel()
    call im#state#emit(im#state#sync_notifications(ctx))
    call im#view#commit_text(get(ctx, 'input', ''))
    call im#view#clean_hl()
    call im#state#reset_frontend()
  endif
  call im#replace#reset()
endfunction"}}}

function! im#engine#ascii_switch(style) abort"{{{
  let ctx = im#rime#switch_ascii_mode(a:style)
  call im#state#emit(im#state#sync_notifications(ctx))
  if !ctx.composing
    call im#view#commit_text(get(ctx, 'committed', ''))
    call im#view#clean_hl()
    call im#state#reset_frontend()
  else
    call im#view#render(ctx)
  endif
  redrawstatus
endfunction"}}}

function! im#engine#toggle_ascii_mode() abort"{{{
  let state = im#state#get()
  if !state.started
    return
  endif
  let value = im#rime#toggle_option('ascii_mode')
  if value is v:null
    echohl WarningMsg
    echom '[IM] failed to toggle ascii_mode (backend not responding?)'
    echohl None
    return
  endif
  let state.switches['ascii_mode'] = value ? 1 : 0
  redrawstatus
endfunction"}}}

function! im#engine#toggle_ascii_punct() abort"{{{
  let state = im#state#get()
  if !state.started
    return
  endif
  let value = im#rime#toggle_option('ascii_punct')
  if value is v:null
    echohl WarningMsg
    echom '[IM] failed to toggle ascii_punct (backend not responding?)'
    echohl None
    return
  endif
  let state.switches['ascii_punct'] = value ? 1 : 0
  redrawstatus
endfunction"}}}
