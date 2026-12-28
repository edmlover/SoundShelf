'use strict'
const fs = require('node:fs')
const fsp = fs.promises
const { join, resolve } = require('node:path')
const { createHash } = require('node:crypto')
const { spawn } = require('node:child_process')
const { Readable, Transform } = require('node:stream')
const { pipeline } = require('node:stream/promises')
const { net } = require('electron')

const files = Object.freeze({
  xxs: ['XXS', 109200100, '2557ac6ae340055f69cf6c2213899a123817d776', '6d431770e34c278dbfdebc227da16729a406a2e667a75c9899f926794017176a', '312339902dced5935bf90f0491abf9ce964f3321906db54bd189fda05edd32a3'],
  xs: ['XS', 193258436, '6161f029d086c8872f586980d3a896fe59e30b7c', '9b20cff586925a445bc739cc3629dd7b9fb17925dea2ad8eecfd9c68122e3e42', 'f3db12285f3309e8790feae20983b297f0a9710cb4a4e81e32f663c6b917f69c'],
  small: ['S', 415615468, 'c36ea6e8f98edc0e2ae847c6cf534f72655337d0', '5cf19eefa2d65686851b5f0ae81d22b5918ff6eb9479fa35f762669cca1eab5c', '1f62f815b32726fbbc79116d93f11f75958576084ca556d25902d0e8cfa43dd8'],
  medium: ['M', 611094332, 'e4cfb5be492691f1da7104b0d02b9de1596782db', '126db589ed577759336e83de7517d369102da85a4d15a74d1040989a46f52225', 'd0a4c65a0a9875c4eeabef2034264211958048a90aba4d8de936a08a7e6698fc'],
  large: ['L', 1360323428, '38a427312cb449e7e07ded2f79c3ccbec3d5c727', 'a4d87ec550268146248d37ffdfc13ecf069afab4e16da7f652a7873f62aed09e', '86517d4ea44c734abe3210068c4eadf8cbf923a418c486b01a81b40889fdf9c3'],
})
const configName = 'open_clip_config.json'
const weightName = 'open_clip_model.safetensors'
const digest = value => createHash('sha256').update(value).digest('hex')
async function hashFile(path) {
  const sha = createHash('sha256')
  for await (const chunk of fs.createReadStream(path)) sha.update(chunk)
  return sha.digest('hex')
}

class ModelLibrary {
  constructor(userData, workspace, engineHome, send) {
    this.workspace = workspace
    this.worker = join(engineHome, 'clap2_worker.py')
    this.send = send
    this.base = join(userData, 'models')
    this.configPath = join(userData, 'models.json')
    this.entries = { links: {}, model: 'clap', device: 'auto', python: null }
    try { Object.assign(this.entries, JSON.parse(fs.readFileSync(this.configPath, 'utf8'))) } catch {}
    this.downloads = new Map()
    this.verified = new Map()
    this.runtime = null
    this.probing = null
    this.activeDownload = false
  }

  save() {
    fs.mkdirSync(resolve(this.configPath, '..'), { recursive: true })
    const temp = this.configPath + '.tmp'
    fs.writeFileSync(temp, JSON.stringify(this.entries, null, 2))
    fs.renameSync(temp, this.configPath)
  }

  python() {
    const local = join(this.workspace, '.gpu-bench', 'Scripts', 'python.exe')
    return this.entries.python || (fs.existsSync(local) ? local : null)
  }

  inspect(key, folder) {
    if (!folder) return null
    try {
      const weights = fs.statSync(join(folder, weightName))
      if (!weights.isFile() || weights.size !== files[key][1]) return null
      const cfg = join(folder, configName)
      if (fs.statSync(cfg).size > 16000 || digest(fs.readFileSync(cfg)) !== files[key][4]) return null
      return { folder, stamp: weights.mtimeMs + ':' + weights.ctimeMs }
    } catch { return null }
  }

  locate(key) {
    const managed = join(this.base, key)
    const linked = this.entries.links[key]
    const existing = key === 'large'
      ? join(this.workspace, 'models', 'clap2L')
      : join(this.workspace, 'models', 'clap2-benchmark', key)
    for (const [folder, source] of [[linked, 'linked'], [managed, 'downloaded'], [existing, 'linked']]) {
      const entry = this.inspect(key, folder)
      if (entry) return { ...entry, source }
    }
    return null
  }

  info() {
    return {
      model: this.entries.model, device: this.entries.device, python: this.python(), runtime: this.runtime,
      rows: Object.entries(files).map(([key, [name, bytes]]) => {
        const item = this.locate(key)
        return { key, name: 'CLAP2-' + name, bytes, ...item, download: this.downloads.get(key)?.status }
      }),
    }
  }

  probe(force = false) {
    const python = this.python()
    if (!python) return Promise.resolve(null)
    if (!force && this.runtime?.path === python) return Promise.resolve(this.runtime)
    if (this.probing) return this.probing
    this.probing = new Promise(done => {
      const child = spawn(python, ['-X', 'utf8', '-u', this.worker, '--probe'], { windowsHide: true })
      let output = ''
      child.stdout.setEncoding('utf8')
      child.stdout.on('data', part => { output += part })
      child.stderr.resume()
      const timer = setTimeout(() => child.kill(), 25000)
      const settle = () => {
        clearTimeout(timer)
        try {
          const value = JSON.parse(output.trim().split(/\r?\n/).at(-1))
          this.runtime = { ...value, path: python, ready: !value.error }
        } catch { this.runtime = { path: python, ready: false, error: '无法启动 OpenCLIP。请连接已安装 PyTorch 和 OpenCLIP 的 Python 环境。' } }
        done(this.runtime)
      }
      child.once('error', settle)
      child.once('close', settle)
    }).finally(() => { this.probing = null })
    return this.probing
  }

  async selectRuntime(path) {
    if (this.probing) await this.probing
    this.entries.python = path
    this.runtime = null
    this.save()
    await this.probe(true)
    return this.info()
  }

  async link(folder) {
    const found = {}
    const directories = [[folder, 0]]
    // Accept either a single checkpoint folder or a parent with model folders.
    for (let i = 0; i < directories.length && i < 80; i++) {
      const [candidate, depth] = directories[i]
      for (const key of Object.keys(files)) {
        const item = this.inspect(key, candidate)
        if (item && !found[key]) {
          await this.verify(key, item)
          found[key] = candidate
        }
      }
      if (depth >= 2) continue
      const children = await fsp.readdir(candidate, { withFileTypes: true })
      for (const child of children) {
        if (child.isDirectory() && !child.name.startsWith('.')) directories.push([join(candidate, child.name), depth + 1])
      }
    }
    if (!Object.keys(found).length) throw Error('没有找到匹配的官方 CLAP2 权重和 open_clip_config.json。可选择模型所在目录或其上一级。')
    Object.assign(this.entries.links, found)
    this.save()
    return this.info()
  }

  async verify(key, item) {
    const cacheKey = key + ':' + item.folder
    if (this.verified.get(cacheKey) === item.stamp) return
    if (await hashFile(join(item.folder, weightName)) !== files[key][3]) throw Error('权重校验失败，请重新连接或下载该档模型')
    this.verified.set(cacheKey, item.stamp)
  }

  async select(model, device) {
    if (model !== 'clap' && !Object.hasOwn(files, model)) throw Error('未知模型')
    if (!['cpu', 'cuda', 'auto'].includes(device)) throw Error('未知设备')
    if (model !== 'clap' && !this.locate(model)) throw Error('请先连接或下载此模型')
    this.entries.model = model
    this.entries.device = device
    this.save()
    return this.info()
  }

  async parameters(task, check, model=this.entries.model) {
    if (model!=='clap' && !Object.hasOwn(files,model)) throw Error('未知模型')
    const { device } = this.entries
    const clean = { ...task, model, device, python: null, modelPath: null, gpu: false }
    if (model === 'clap') return { ...clean, device: 'cpu' }
    const item = this.locate(model)
    if (check && !item) throw Error('所选模型已离线。请重新连接模型目录或换一档。')
    const runtime = check ? await this.probe() : this.runtime
    if (check && !runtime?.ready) throw Error(runtime?.error || '请到模型管理连接 Python 运行环境')
    if (check && device === 'cuda' && !runtime.cuda) throw Error('运行环境未检测到 CUDA，请在模型管理选择 CPU 或自动')
    if (check) await this.verify(model, item)
    return { ...clean, python: runtime?.path || this.python(), modelPath: item?.folder, gpu: Boolean(runtime?.cuda) }
  }

  startDownload(key) {
    const keys = key === 'all' ? Object.keys(files) : [key]
    for (const id of keys) {
      if (!Object.hasOwn(files, id)) throw Error('未知模型')
      if (this.locate(id) || ['queued', 'running'].includes(this.downloads.get(id)?.status.state)) continue
      this.downloads.set(id, { controller: new AbortController(), status: { state: 'queued', received: 0 } })
    }
    this.drain().catch(error => console.error(error))
    return this.info()
  }

  cancelDownload(key) {
    const item = this.downloads.get(key)
    if (!item) return this.info()
    item.controller.abort()
    if (item.status.state === 'queued') item.status.state = 'paused'
    return this.info()
  }

  async drain() {
    if (this.activeDownload) return
    this.activeDownload = true
    try {
      for (;;) {
        const entry = [...this.downloads].find(([, item]) => item.status.state === 'queued')
        if (!entry) break
        const [key, item] = entry
        try {
          item.status.state = 'running'
          await this.download(key, item)
          item.status.state = 'done'
        } catch (error) {
          item.status.state = item.controller.signal.aborted ? 'paused' : 'failed'
          item.status.error = error.message
        }
        this.send({ event: 'models', ...this.info() })
      }
    } finally { this.activeDownload = false }
  }

  async download(key, item) {
    const [, bytes, rev, sha, configSha] = files[key]
    const repo = 'laion/clap2-' + key + '-audioxl-s1B'
    const baseURL = 'https://huggingface.co/' + repo + '/resolve/' + rev + '/'
    const folder = join(this.base, key)
    await fsp.mkdir(folder, { recursive: true })
    const signal = item.controller.signal
    const part = join(folder, weightName + '.part')
    let offset = (await fsp.stat(part).catch(() => null))?.size || 0
    if (offset > bytes) offset = 0
    const space = await fsp.statfs(folder)
    if (space.bavail * space.bsize < bytes - offset + 1_000_000) throw Error('模型目录所在磁盘空间不足')
    item.status.received = offset
    this.send({ event: 'models', ...this.info() })
    const cfg = await net.fetch(baseURL + configName, { signal: AbortSignal.any([signal, AbortSignal.timeout(45000)]) })
    if (!cfg.ok) throw Error('模型配置下载失败 · HTTP ' + cfg.status)
    const config = Buffer.from(await cfg.arrayBuffer())
    if (digest(config) !== configSha) throw Error('模型配置校验失败')
    if (offset !== bytes) {
      let lastUpdate = 0
      const controller = new AbortController()
      const combined = AbortSignal.any([signal, controller.signal])
      let timer
      const refreshTimer = () => {
        clearTimeout(timer)
        timer = setTimeout(() => controller.abort(new Error('下载无响应，可点继续重试')), 90000)
      }
      try {
        refreshTimer()
        const response = await net.fetch(baseURL + weightName, {
          signal: combined, headers: offset ? { Range: 'bytes=' + offset + '-' } : {},
        })
        if (!response.ok || !response.body) throw Error('权重下载失败 · HTTP ' + response.status)
        if (response.status === 206 && !response.headers.get('content-range')?.startsWith('bytes ' + offset + '-')) throw Error('续传位置不匹配')
        if (response.status !== 206) offset = 0
        item.status.received = offset
        const meter = new Transform({
          transform: (chunk, _, callback) => {
            refreshTimer()
            item.status.received += chunk.length
            if (item.status.received > bytes) return callback(Error('下载大小超出官方权重'))
            if (Date.now() - lastUpdate > 300) {
              lastUpdate = Date.now()
              this.send({ event: 'modelDownload', key, status: item.status })
            }
            callback(null, chunk)
          },
        })
        await pipeline(Readable.fromWeb(response.body), meter, fs.createWriteStream(part, { flags: offset ? 'a' : 'w' }), { signal: combined })
      } finally { clearTimeout(timer) }
    }
    if ((await fsp.stat(part)).size !== bytes) throw Error('下载尚未完成，可点继续重试')
    if (await hashFile(part) !== sha) {
      await fsp.unlink(part)
      throw Error('权重校验失败，请重新下载')
    }
    signal.throwIfAborted()
    await fsp.writeFile(join(folder, configName), config)
    await fsp.rename(part, join(folder, weightName))
    this.verified.set(key + ':' + folder, this.inspect(key, folder).stamp)
  }

  close() {
    for (const item of this.downloads.values()) item.controller.abort()
  }
}

module.exports = { ModelLibrary }
