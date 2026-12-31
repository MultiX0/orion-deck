" Orion for Vim and Neovim:  :colorscheme orion
" With 24 bit colours (:set termguicolors) and with the terminal's own sixteen. The background is the terminal's own.
set background=dark
highlight clear
if exists('syntax_on') | syntax reset | endif
let g:colors_name = 'orion'

" name: 24 bit colour, number among the terminal's sixteen
let s:ink = {
  \ '-':      ['NONE', 'NONE'],     'ground': ['#09090b', 0],   'card':   ['#111115', 'NONE'], 'raised': ['#16161c', 'NONE'],
  \ 'mark':   ['#1a2535', 8],       'white':  ['#f4f4f5', 15],  'text':   ['#e4e4e7', 'NONE'], 'soft':   ['#d4d4d8', 7],
  \ 'muted':  ['#9a9aa3', 8],       'dim':    ['#71717a', 8],   'faint':  ['#3f3f46', 8],      'accent': ['#a8ccd8', 6],
  \ 'blue':   ['#7cb8ce', 4],       'green':  ['#9dbfab', 2],   'sand':   ['#cdb98a', 3],      'red':    ['#cf9a9a', 1],
  \ 'violet': ['#b6a8c8', 5],       'under':  ['#1d2b24', 'NONE'], 'over': ['#2b1f20', 'NONE'], 'change': ['#2a2619', 'NONE'] }

function! s:paint(ink, ground, how, groups) abort
  let [l:f, l:b, l:h] = [s:ink[a:ink], s:ink[a:ground], a:how ==# '' ? 'NONE' : a:how]
  for l:g in split(a:groups)
    execute 'highlight' l:g 'guifg=' . l:f[0] 'guibg=' . l:b[0] 'gui=' . l:h 'guisp=' . l:f[0] 'ctermfg=' . l:f[1] 'ctermbg=' . l:b[1] 'cterm=' . l:h
  endfor
endfunction

" the page
call s:paint('text',   has('gui_running') ? 'ground' : '-', '', 'Normal')
call s:paint('faint',  '-',      '',        'NonText SpecialKey Whitespace EndOfBuffer Conceal VertSplit WinSeparator Ignore')
call s:paint('faint',  '-',      '',        'LineNr LineNrAbove LineNrBelow SignColumn FoldColumn CursorLineFold CursorLineSign')
call s:paint('accent', '-',      '',        'CursorLineNr Directory Question MoreMsg ModeMsg')
call s:paint('-',      'card',   '',        'CursorLine CursorColumn ColorColumn')
call s:paint('muted',  'card',   '',        'Folded')
call s:paint('ground', 'accent', '',        'Cursor lCursor TermCursor')
call s:paint('white',  '-',      'bold',    'Title')
call s:paint('red',    '-',      '',        'ErrorMsg')
call s:paint('sand',   '-',      '',        'WarningMsg')
" marked, found, matching
call s:paint('white',  'mark',   '',        'Visual VisualNOS QuickFixLine')
call s:paint('ground', 'blue',   '',        'Search WildMenu')
call s:paint('ground', 'accent', '',        'IncSearch CurSearch Substitute')
call s:paint('white',  '-',      'bold,underline', 'MatchParen')
" bars and small windows
call s:paint('white',  'raised', '',        'StatusLine StatusLineTerm TabLineSel WinBar')
call s:paint('dim',    'card',   '',        'StatusLineNC StatusLineTermNC TabLine TabLineFill WinBarNC')
call s:paint('soft',   'raised', '',        'Pmenu NormalFloat ToolbarLine')
call s:paint('ground', 'accent', '',        'PmenuSel ToolbarButton')
call s:paint('dim',    'raised', '',        'PmenuSbar FloatBorder PmenuExtra PmenuKind')
call s:paint('ground', 'faint',  '',        'PmenuThumb')
call s:paint('accent', 'raised', '',        'FloatTitle')
" the language
call s:paint('dim',    '-',      'italic',  'Comment SpecialComment')
call s:paint('green',  '-',      '',        'String Character')
call s:paint('sand',   '-',      '',        'Constant Number Boolean Float')
call s:paint('text',   '-',      '',        'Identifier Delimiter')
call s:paint('accent', '-',      '',        'Function Special SpecialChar Tag Debug')
call s:paint('blue',   '-',      '',        'Statement Conditional Repeat Label Keyword Exception StorageClass Structure')
call s:paint('muted',  '-',      '',        'Operator')
call s:paint('violet', '-',      '',        'PreProc Include Define Macro PreCondit Type Typedef')
call s:paint('blue',   '-',      'underline', 'Underlined')
call s:paint('sand',   '-',      'bold',    'Todo')
call s:paint('red',    '-',      '',        'Error')
" differences, spelling, messages about the code
call s:paint('green',  'under',  '',        'DiffAdd')
call s:paint('red',    'over',   '',        'DiffDelete')
call s:paint('sand',   'change', '',        'DiffChange')
call s:paint('white',  'change', 'bold',    'DiffText')
call s:paint('green',  '-',      '',        'Added diffAdded DiagnosticOk')
call s:paint('red',    '-',      '',        'Removed diffRemoved DiagnosticError')
call s:paint('sand',   '-',      '',        'Changed diffChanged DiagnosticWarn')
call s:paint('blue',   '-',      '',        'DiagnosticInfo')
call s:paint('dim',    '-',      '',        'DiagnosticHint')
call s:paint('red',    '-',      'undercurl', 'SpellBad DiagnosticUnderlineError')
call s:paint('sand',   '-',      'undercurl', 'SpellCap DiagnosticUnderlineWarn')
call s:paint('blue',   '-',      'undercurl', 'SpellLocal SpellRare DiagnosticUnderlineInfo DiagnosticUnderlineHint')

" :terminal
let g:terminal_ansi_colors = ['#09090b', '#cf9a9a', '#9dbfab', '#cdb98a', '#7cb8ce', '#b6a8c8', '#a8ccd8', '#d4d4d8',
  \ '#71717a', '#e0b4b4', '#b7d3c2', '#e0cfa6', '#a3cfe0', '#cdc2dc', '#c6e0e9', '#f4f4f5']
if has('nvim')
  for s:i in range(16) | let g:terminal_color_{s:i} = g:terminal_ansi_colors[s:i] | endfor
  unlet g:terminal_ansi_colors s:i
endif
delfunction s:paint
unlet s:ink
