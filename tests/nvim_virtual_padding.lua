local a=vim.api
vim.opt.rtp:prepend(vim.env.RIME_TEST_ROOT or vim.fn.getcwd())
vim.o.virtualedit='all'
for _,case in ipairs({{0,0},{2,0},{5,0},{0,3},{2,3}}) do
  local display,offset=unpack(case)
  local prefix=string.rep('长段中文',50)..'2'
  a.nvim_buf_set_lines(0,0,-1,false,{prefix})
  a.nvim_buf_clear_namespace(0,-1,0,-1)
  if display>0 then
    a.nvim_buf_set_extmark(0,a.nvim_create_namespace('test'),0,#prefix-1,
      {virt_text={{string.rep('x',display)}},virt_text_pos='inline'})
  end
  vim.fn.cursor({1,#prefix+1,offset,0})
  vim.fn['im#state#start_composition']()
  vim.fn['im#view#commit_text']('1')
  local line=a.nvim_get_current_line()
  print(display,offset,line:sub(#prefix))
  assert(line==prefix..string.rep(' ',offset)..'1')
end
