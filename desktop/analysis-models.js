'use strict'
// Renderer state mirrors the model registry. The main process resolves trusted paths.
let modelState = { model: 'clap', device: 'auto', runtime: null, rows: [] }
let modelReturn = null
let warmingModel = null
const modelNames = {
  clap: 'CLAP · INT8', xxs: 'CLAP2-XXS', xs: 'CLAP2-XS',
  small: 'CLAP2-S', medium: 'CLAP2-M', large: 'CLAP2-L',
}
const modelLabel = key => modelNames[key] || modelNames.clap
const deviceLabel = key => key === 'cuda' ? 'GPU' : 'CPU'
const modelBytes = n => n >= 1e9 ? (n / 1e9).toFixed(2) + ' GB' : Math.round(n / 1e6) + ' MB'

function activeDevice() {
  if (modelState.model === 'clap') return 'cpu'
  if (modelState.device === 'auto') return modelState.runtime?.cuda ? 'cuda' : 'cpu'
  return modelState.device
}

function applyModelState(state) {
  if (!state) return
  modelState = state
  if ($('#modelList')) drawModels()
  if ($('#planModel')) {
    $('#planModel').innerHTML = icon('cpu') + esc(modelLabel(state.model)) + ' · ' + deviceLabel(activeDevice()) + icon('chevron-down')
  }
  if (typeof syncQuick === 'function') syncQuick()
}

async function initModels() {
  applyModelState(await call('models'))
  if (modelState.model !== 'clap' && modelState.python) {
    applyModelState(await call('modelProbe'))
  }
}

function modelNotice(message) {
  const note = $('#modelNotice')
  if (note && modal.open) note.textContent = message
  else notify(message)
}

function finishModelWarm(result) {
  warmingModel = null
  drawModels()
  modelNotice(result.state === 'done'
    ? modelLabel(result.model) + ' 已在 ' + deviceLabel(result.device) + ' 上就绪'
    : '预热失败 · ' + result.error)
}

async function modelCall(method, data, buttonEl) {
  if (buttonEl) buttonEl.disabled = true
  try {
    const result = await call(method, data)
    applyModelState(result)
    return result
  } catch (error) {
    modelNotice(error.message.replace(/^.*?Error:\s*/,''))
  } finally {
    if (buttonEl?.isConnected) buttonEl.disabled = false
  }
}

function downloadProgress(key, status) {
  const row = modelState.rows.find(item => item.key === key)
  if (!row) return
  row.download = status
  const el = $('#modelList')?.querySelector('[data-model-row="' + key + '"]')
  if (!el) return
  const meter = el.querySelector('progress')
  if (meter) meter.value = status.received
  const label = el.querySelector('.downloadStatus')
  if (label) label.textContent = modelBytes(status.received) + ' / ' + modelBytes(row.bytes)
}

function modelDownloadActions(row) {
  const status = row.download
  if (status?.state === 'running' || status?.state === 'queued') {
    return '<button data-cancel="' + row.key + '">' + (status.state === 'queued' ? '取消排队' : '暂停') + '</button>'
  }
  const mode = status?.state === 'paused' || status?.state === 'failed' ? '继续下载' : '下载'
  return '<button data-download="' + row.key + '">' + icon('download') + mode + '</button>'
}

function drawModels() {
  const list = $('#modelList')
  if (!list) return
  const state = modelState
  const runtime = state.runtime
  const runtimeText = runtime?.ready
    ? runtime.cuda ? runtime.gpu : 'OpenCLIP · CPU'
    : state.python && !runtime ? '正在检测本机运行环境…' : '连接 OpenCLIP 运行环境'
  $('#runtimeState').textContent = runtimeText
  $('#runtimeState').title = state.python || ''
  $('#runtimeNote').textContent = runtime?.error || (runtime?.ready ? 'PyTorch ' + runtime.torch
    : state.python ? '' : '可选择已安装 PyTorch 和 OpenCLIP 的 Python 环境。')
  $('#runtimeNote').title = state.python || ''
  $('#computeChoice').value = state.device
  $('#warmModel').disabled = state.model === 'clap' || !runtime?.ready || !state.rows.some(row=>row.key===state.model&&row.source) || !!warmingModel
  $('#warmModel').textContent = warmingModel ? '正在预热…' : '预热所选模型'
  const rows = [{ key:'clap', name:modelLabel('clap'), bytes:82027689, source:'builtin' }, ...state.rows]
  list.innerHTML = rows.map(row => {
    const selectedModel = state.model === row.key
    const status = row.download
    const activeDownload = status?.state === 'running' || status?.state === 'queued'
    const source = row.source === 'linked' ? '本地引用' : row.source === 'downloaded' ? '已下载' : row.source === 'builtin' ? '随软件提供 · CPU' : '可选模型'
    return `<div class="modelRow ${selectedModel?'currentModel':''}" data-model-row="${row.key}">
      <div class="modelRowInfo"><strong>${row.name}</strong><small title="${esc(row.folder || '')}">${source} · ${modelBytes(row.bytes)}${selectedModel?' · 当前使用':''}</small></div>
      <div class="modelRowActions">${row.source
        ? `<button data-use-model="${row.key}" ${selectedModel?'disabled':''}>${selectedModel?'已选用':'使用'}</button>`
        : modelDownloadActions(row)}</div>
      ${activeDownload ? `<div class="modelTransfer"><progress max="${row.bytes}" value="${status.received}"></progress><small class="downloadStatus">${status.state==='queued'?'等待下载':modelBytes(status.received)+' / '+modelBytes(row.bytes)}</small></div>` : ''}
      ${status?.state === 'failed' && !row.source ? `<small class="modelError">${esc(status.error)}</small>` : ''}
    </div>`
  }).join('')
  const missing = state.rows.filter(row => !row.source && !['running','queued'].includes(row.download?.state))
  const total = missing.reduce((sum, row) => sum + row.bytes, 0)
  $('#modelDownloadAll').disabled = !total
  $('#modelDownloadAll').hidden = !total
  $('#modelDownloadAll').textContent = '下载全部缺失 · ' + modelBytes(total)
}

async function openModels(back = null) {
  modelReturn = back
  pop('模型管理', `
    <div class="modelRuntime">
      <div><small>CLAP2 运行环境</small><strong id="runtimeState">正在检测…</strong></div>
      <button id="chooseRuntime">${icon('link')}连接环境</button>
      <p id="runtimeNote"></p>
      <label class="computeSetting"><span>CLAP2 分析设备</span><select id="computeChoice">
        <option value="auto">自动 · 优先 GPU</option><option value="cpu">CPU</option><option value="cuda">CUDA GPU</option>
      </select></label>
    </div>
    <div class="actions modelLibraryActions"><button id="linkWeights">${icon('folder-open')}引用本地目录</button><button id="warmModel">预热所选模型</button><button id="modelDownloadAll">下载全部缺失</button></div>
    <p id="modelNotice" role="status">已引用的模型直接读取原文件，选用后用于新任务。</p>
    <div id="modelList"></div>
    ${back ? '<div class="actions bottom"><button id="modelsBack">返回</button></div>' : ''}`)
  modal.className = 'workflow modelDialog'
  const view = $('#modelList')
  button('chooseRuntime', e => modelCall('modelRuntime', {}, e.currentTarget))
  button('linkWeights', async e => {
    modelNotice('请选择单个模型目录，或包含多个模型的上一级目录。')
    const result = await modelCall('modelLink', {}, e.currentTarget)
    if (result) modelNotice('已连接本地模型。点「使用」可切换。')
  })
  button('modelDownloadAll', e => modelCall('modelDownload', {key:'all'}, e.currentTarget))
  button('warmModel', async () => {
    warmingModel = modelState.model
    drawModels()
    modelNotice('正在预热 ' + modelLabel(warmingModel) + '，可以继续浏览素材。')
    try { await call('modelWarm', {threads:modelThreads()}) }
    catch (error) { finishModelWarm({state:'failed',error:error.message.replace(/^.*?Error:\s*/,'')}) }
  })
  if (back) button('modelsBack', () => modelReturn?.())
  $('#computeChoice').onchange = async e => {
    const value = e.target.value
    const result = await modelCall('modelSelect', { model: modelState.model, device:value }, e.target)
    if (!result) drawModels()
  }
  view.onclick = async e => {
    const target = e.target.closest('button')
    if (!target) return
    const { useModel, download, cancel } = target.dataset
    if (useModel) {
      const result = await modelCall('modelSelect', { model:useModel, device:modelState.device }, target)
      if (result) modelNotice('新任务将使用 ' + modelLabel(useModel) + '。')
    }
    if (download) await modelCall('modelDownload', { key:download }, target)
    if (cancel) await modelCall('modelCancelDownload', { key:cancel }, target)
  }
  applyModelState(await call('models'))
  if (modelState.python && view.isConnected) applyModelState(await call('modelProbe'))
}

const durationLabel = seconds => seconds < 1 ? Math.round(seconds * 1000) + ' 毫秒'
  : seconds < 10 ? seconds.toFixed(1) + ' 秒' : elapsed(seconds)
const estimateRange = estimate => durationLabel(Math.max(.02, estimate.low)) + '–' + durationLabel(Math.max(.02, estimate.high))
let planSequence = 0

async function estimateContext(paths, target) {
  target.textContent = modelLabel(modelState.model) + ' · 正在估算…'
  try {
    const estimate = await call('estimate', {type:'analyze',paths,profile:currentProfile(),threads:modelThreads()})
    if (target.isConnected) {
      target.textContent = modelLabel(estimate.model) + ' · 约 ' + estimateRange(estimate)
        + (estimate.startup ? ' · 首次另约 ' + durationLabel(estimate.startup) : '')
    }
  } catch {
    if (target.isConnected) target.textContent = modelLabel(modelState.model)
  }
}

async function previewAnalysis(params, label, confirmLabel = '') {
  const area = $('#planEstimate')
  if (!area) return
  const seq = ++planSequence
  area.innerHTML = '<strong>' + esc(label) + '</strong><span>正在估算…</span>'
  try {
    const estimate = await call('estimate', { ...params, type:'analyze', threads:modelThreads(), profile:opt.profile, caution:opt.caution })
    if (!area.isConnected || seq !== planSequence) return
    if (!estimate.total) {
      area.innerHTML = '<strong>' + esc(label) + '</strong><span>范围内没有待分析声音</span>'
      return
    }
    const notes = [
      estimate.startup ? '首次加载另约 ' + durationLabel(estimate.startup) : '模型已就绪',
      estimate.unknown ? num(estimate.unknown) + ' 条时长未知' : '',
      estimate.queued ? '前方 ' + estimate.queued + ' 个任务' : '',
    ].filter(Boolean)
    area.innerHTML = `<div class="planTime"><span>${esc(label)} · ${num(estimate.total)} 条</span><strong>约 ${estimateRange(estimate)}</strong></div>
      <small>${notes.join(' · ')}</small>
      ${confirmLabel ? `<button class="primary" id="confirmPlan">${esc(confirmLabel)}</button>` : ''}`
    if (confirmLabel) button('confirmPlan', async e => {
      e.currentTarget.disabled = true
      const result = await run({ type:'analyze', ...params })
      if (result && area.isConnected) {
        area.innerHTML = '<span>已提交 · ' + esc(label) + '</span>'
      } else if ($('#confirmPlan')) $('#confirmPlan').disabled = false
    })
  } catch (error) {
    if (area.isConnected && seq === planSequence) area.textContent = error.message
  }
}
