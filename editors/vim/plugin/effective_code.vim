" effective-code Vim plugin: 3D DSA visualizer + LeetCode CLI inside Vim

if exists('g:loaded_effective_code')
  finish
endif
let g:loaded_effective_code = 1

function! s:ResolveBin() abort
  if exists('g:effective_code_bin') && !empty(g:effective_code_bin)
    return g:effective_code_bin
  endif
  if executable('effective-code')
    return 'effective-code'
  endif
  let l:xdg = empty($XDG_CONFIG_HOME) ? expand('~/.config') : $XDG_CONFIG_HOME
  let l:cfg_bin = l:xdg . '/effective-code/bin_path'
  if filereadable(l:cfg_bin)
    let l:lines = readfile(l:cfg_bin)
    if !empty(l:lines) && executable(l:lines[0])
      return l:lines[0]
    endif
  endif
  let l:local = getcwd() . '/effective-code'
  if executable(l:local)
    return l:local
  endif
  return 'python3 -m effective_code.cli'
endfunction

if !exists('g:effective_code_lang')
  let g:effective_code_lang = 'python3'
endif

function! s:CurrentTarget(arg) abort
  if !empty(a:arg)
    return a:arg
  endif
  let l:file = expand('%:p')
  if !empty(l:file) && filereadable(l:file)
    return l:file
  endif
  return input('Problem ID or slug: ')
endfunction

function! s:RunTerm(cmd, vertical, auto_close, keep_focus) abort
  if exists('*term_start')
    let l:opts = {'curwin': 1}
    if a:auto_close
      let l:opts['term_finish'] = 'close'
    endif
    if a:vertical
      botright vnew
      vertical resize 76
      call term_start(['/bin/sh', '-c', a:cmd], l:opts)
    else
      botright new
      call term_start(['/bin/sh', '-c', a:cmd], l:opts)
    endif
    if a:keep_focus
      wincmd p
    endif
  else
    execute '!' . a:cmd
  endif
endfunction

function! s:LaunchExternalViz(args) abort
  let l:cmd = s:ResolveBin() . ' ' . a:args
  if !empty($TMUX) && executable('tmux')
    call system('tmux new-window -n ecode-viz ' . shellescape(l:cmd))
    echom 'Launched effective-code visualizer in a new tmux window.'
    return
  endif
  if !empty($DISPLAY) || !empty($WAYLAND_DISPLAY)
    for l:term in ['kitty', 'alacritty', 'gnome-terminal', 'konsole', 'xfce4-terminal', 'x-terminal-emulator', 'xterm']
      if executable(l:term)
        let l:flag = (l:term ==# 'gnome-terminal') ? ' -- ' : ((l:term ==# 'xfce4-terminal') ? ' -x ' : ' -e ')
        if exists('*job_start')
          call job_start(['/bin/sh', '-c', l:term . l:flag . l:cmd])
        else
          silent execute '!' . l:term . l:flag . l:cmd . ' &'
        endif
        echom 'Launched effective-code visualizer in ' . l:term . ' (outside Vim).'
        return
      endif
    endfor
  endif
  echom 'Run in another terminal: ' . l:cmd
endfunction

function! EcodeViz(...) abort
  let l:tgt = s:CurrentTarget(a:0 > 0 ? a:1 : '')
  if empty(l:tgt)
    return
  endif
  call s:LaunchExternalViz('viz ' . shellescape(l:tgt))
endfunction

function! EcodeTrace() abort
  let l:file = expand('%:p')
  if empty(l:file)
    echoerr 'Save or open a solution file first.'
    return
  endif
  write
  call s:LaunchExternalViz('viz ' . shellescape(l:file) . ' --view trace')
endfunction

function! EcodeShow(...) abort
  let l:tgt = s:CurrentTarget(a:0 > 0 ? a:1 : '')
  if empty(l:tgt)
    return
  endif
  let l:lines = systemlist(s:ResolveBin() . ' show ' . shellescape(l:tgt) . ' --plain')
  if v:shell_error != 0 || empty(l:lines)
    echohl ErrorMsg | echo 'Failed to fetch problem description.' | echohl None
    return
  endif
  topleft vnew
  vertical resize 56
  setlocal buftype=nofile bufhidden=wipe noswapfile filetype=markdown wrap linebreak nonumber norelativenumber
  call setline(1, l:lines)
  setlocal nomodifiable
  nnoremap <buffer> <silent> q :close<CR>
endfunction

function! EcodePick(problem, ...) abort
  let l:lang = a:0 > 0 ? a:1 : g:effective_code_lang
  let l:out = system(s:ResolveBin() . ' pick ' . shellescape(a:problem) . ' --lang ' . shellescape(l:lang))
  if v:shell_error != 0
    echohl ErrorMsg | echo l:out | echohl None
    return
  endif
  let l:match = matchlist(l:out, 'Ready:\s\+\([^\n(]\+\)')
  if len(l:match) > 1
    let l:path = trim(l:match[1])
    execute 'edit ' . fnameescape(l:path)
    call EcodeShow(l:path)
    wincmd p
  else
    echo l:out
  endif
endfunction

function! EcodeTest() abort
  let l:file = expand('%:p')
  if empty(l:file)
    echoerr 'Save or open a solution file first.'
    return
  endif
  write
  call s:RunTerm(s:ResolveBin() . ' test ' . shellescape(l:file), 0, 0, 0)
endfunction

function! EcodeSubmit() abort
  let l:file = expand('%:p')
  if empty(l:file)
    echoerr 'Save or open a solution file first.'
    return
  endif
  write
  call s:RunTerm(s:ResolveBin() . ' submit ' . shellescape(l:file), 0, 0, 0)
endfunction

function! EcodeLogin() abort
  call s:RunTerm(s:ResolveBin() . ' login', 0, 0, 0)
endfunction

function! EcodeList(...) abort
  let l:q = a:0 > 0 ? (' --search ' . shellescape(a:1)) : ''
  let l:page = a:0 > 1 ? a:2 : 1
  let l:lines = systemlist(s:ResolveBin() . ' list --plain --limit 40 --page ' . l:page . l:q)
  botright 18new
  setlocal buftype=nofile bufhidden=wipe noswapfile nomodifiable
  setlocal modifiable
  call setline(1, l:lines)
  setlocal nomodifiable
  nnoremap <buffer> <silent> q :close<CR>
  execute 'nnoremap <buffer> <silent> n :close \| call EcodeList(' . string(a:0 > 0 ? a:1 : '') . ', ' . (l:page + 1) . ')<CR>'
  execute 'nnoremap <buffer> <silent> p :close \| call EcodeList(' . string(a:0 > 0 ? a:1 : '') . ', ' . max([1, l:page - 1]) . ')<CR>'
  nnoremap <buffer> <silent> <CR> :let b:ec_m = matchlist(getline('.'), '\[\([a-z0-9-]\+\)\]\s*$') \| if len(b:ec_m) > 1 \| close \| call EcodePick(b:ec_m[1]) \| endif<CR>
endfunction

command! -nargs=? EcodeViz call EcodeViz(<f-args>)
command! EcodeTrace call EcodeTrace()
command! -nargs=? EcodeShow call EcodeShow(<f-args>)
command! -nargs=+ EcodePick call EcodePick(<f-args>)
command! EcodeTest call EcodeTest()
command! EcodeSubmit call EcodeSubmit()
command! EcodeLogin call EcodeLogin()
command! -nargs=? EcodeList call EcodeList(<f-args>)
command! EcodeDaily call s:RunTerm(s:ResolveBin() . ' daily', 0, 0, 0)
command! EcodeStat call s:RunTerm(s:ResolveBin() . ' whoami', 0, 0, 0)

nnoremap <silent> <leader>ev :EcodeViz<CR>
nnoremap <silent> <leader>er :EcodeTrace<CR>
nnoremap <silent> <leader>es :EcodeShow<CR>
nnoremap <silent> <leader>et :EcodeTest<CR>
nnoremap <silent> <leader>ep :EcodeSubmit<CR>
nnoremap <silent> <leader>ed :EcodeDaily<CR>
nnoremap <silent> <leader>el :EcodeList<CR>
