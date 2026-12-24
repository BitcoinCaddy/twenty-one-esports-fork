import { TEXTS } from './texts.js'

const TOKEN = 'btcrecover-token' // session storage: gone when the tab closes
const LANGUAGE = 'btcrecover-language'
const root = document.getElementById('app')

let language =
  localStorage.getItem(LANGUAGE) || (navigator.language.startsWith('de') ? 'de' : 'en')
let state = null // last answer of /api/state
let view = 'home' // home, form or job
let mode = null
let refresh = null // updates the current view after a poll, or null
let timer = 0
const drafts = {} // inputs per mode, only in the memory of this tab

// --- small helpers ---

function t(key, values = {}) {
  const text = TEXTS[language][key] ?? key
  if (Array.isArray(text)) return text.map((item) => fill(item, values))
  return fill(text, values)
}

const fill = (text, values) => text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? '')

/** Creates an element. Strings become text nodes, never HTML. */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag)
  for (const [name, value] of Object.entries(props)) {
    if (value == null || value === false) continue
    if (name.startsWith('on')) node.addEventListener(name.slice(2), value)
    else if (name in node) node[name] = value
    else node.setAttribute(name, value)
  }
  node.append(...children.flat().filter((child) => child != null && child !== false))
  return node
}

/** Text with `code` in backticks. */
const rich = (text) =>
  text.split('`').map((part, i) => (i % 2 ? h('code', {}, part) : part))

const list = (items, tag = 'ul') =>
  h(tag, {}, items.map((item) => h('li', {}, Array.isArray(item) ? item : rich(item))))

const button = (label, onclick, main) =>
  h('button', { type: 'button', className: main ? 'btn main' : 'btn', onclick }, label)

const number = (value, digits = 0) =>
  value.toLocaleString(language, { maximumFractionDigits: digits })

function duration(seconds) {
  const steps = [
    [86400 * 3, 86400, 'time.days'],
    [3600 * 3, 3600, 'time.hours'],
    [180, 60, 'time.minutes'],
    [0, 1, 'time.seconds'],
  ]
  const [, unit, key] = steps.find(([limit]) => seconds >= limit)
  return t(key, { n: number(Math.ceil(seconds / unit)) })
}

function tips(n) {
  if (mode === 'expert') return []
  return t('not_found.' + (['seed', 'order', 'passphrase'].includes(mode) ? mode : 'password'), { n })
}

// --- server ---

class ApiError extends Error {
  constructor(code, field) {
    super(code)
    this.code = code
    this.field = field
  }
}

async function api(path, body, raw) {
  const headers = { Authorization: 'Bearer ' + (sessionStorage.getItem(TOKEN) || '') }
  const options = { headers }
  if (body !== undefined) {
    options.method = 'POST'
    options.body = raw ? body : JSON.stringify(body)
  }
  let response
  try {
    response = await fetch(path, options)
  } catch {
    throw new ApiError('offline')
  }
  if (response.ok) return response
  const problem = await response.json().catch(() => ({ error: 'server' }))
  if (problem.error === 'login') {
    sessionStorage.removeItem(TOKEN)
    showLogin(t('error.login'))
  }
  throw new ApiError(problem.error, problem.field)
}

const json = async (...args) => (await api(...args)).json()

function explain(error) {
  if (!(error instanceof ApiError)) throw error
  const known = 'error.' + error.code in TEXTS[language]
  return t('error.' + (known ? error.code : 'server'), { field: t(fieldLabel(error.field)) })
}

// --- forms ---

const MODES = ['wallet', 'seed', 'order', 'passphrase', 'bip38', 'expert', 'selftest']
const COINS = ['ethereum', 'litecoin', 'bch', 'dogecoin', 'dash', 'cardano']
const LANGUAGES = {
  en: 'English',
  cs: 'Čeština',
  es: 'Español',
  fr: 'Français',
  it: 'Italiano',
  ja: '日本語',
  ko: '한국어',
  pt: 'Português',
  'zh-hans': '简体中文',
  'zh-hant': '繁體中文',
}
const EXTRACTS = [
  ['Bitcoin Core, Litecoin Core, Dogecoin Core', 'bitcoincore-mkey', 'wallet.dat'],
  ['Electrum 2.x', 'electrum2-partmpk', 'default_wallet'],
  ['Electrum 1.x', 'electrum-halfseed', 'electrum.dat'],
  ['MetaMask', 'metamask-privkey', 'vault.txt', 'extract.metamask'],
  ['Blockchain.com', 'blockchain-main-data', 'wallet.aes.json'],
  ['MultiBit Classic', 'multibit-privkey', 'multibit.key', 'extract.multibit'],
  ['MultiBit HD', 'multibit-hd-data', 'mbhd.wallet.aes'],
  ['Bither', 'bither-partkey', 'address.db'],
  ['Dogechain.info', 'dogechain-privkey', 'wallet.aes.json'],
  ['mSIGNA', 'msigna-partmpk', 'wallet.vault'],
]
const TYPOS = ['case', 'capslock', 'swap', 'repeat', 'delete', 'insert', 'replace']

const isAccountKey = (v) => /[xyz]pub/.test(v.target || '')
const usesTokens = (v) => v.passwordKind === 'tokens'

const target = (help) => [
  { name: 'target', type: 'text', small: true, help },
  {
    name: 'addrLimit',
    type: 'number',
    initial: 10,
    help: 'addrLimit.help',
    show: (v) => !isAccountKey(v) && v.wallet !== 'cardano',
  },
]
const candidates = (label = 'passwords') => [
  { name: 'passwordKind', type: 'choices', options: ['list', 'tokens'] },
  {
    name: 'passwords',
    label,
    type: 'text',
    help: 'passwords.help',
    show: (v) => !v.passwordFile && !usesTokens(v),
  },
  {
    name: 'passwords',
    label: 'tokens',
    type: 'text',
    help: 'tokens.help',
    more: ['tokens.more', 'tokens.rules'],
    show: (v) => !v.passwordFile && usesTokens(v),
  },
  { name: 'passwordFile', type: 'file' },
  { name: 'typos', type: 'checks', options: TYPOS, optional: true },
  {
    name: 'typoCount',
    type: 'select',
    options: () => [1, 2, 3].map((n) => [n, n]),
    help: 'typoCount.help',
    show: (v) => v.typos?.length > 0,
  },
]
const words = (help) => ({ name: 'words', type: 'text', help })
const wallets = (...names) => ({
  name: 'wallet',
  type: 'select',
  options: () => names.map((name) => [name, t('wallet.' + name)]),
})
const length = {
  name: 'length',
  type: 'select',
  options: (v) => {
    const lengths = v.wallet === 'electrum2' ? [12, 13] : [12, 15, 18, 21, 24]
    return [['', t('length.auto')], ...lengths.map((n) => [n, t('length.words', { n })])]
  },
  show: (v) => !['aezeed', 'electrum1'].includes(v.wallet),
}
const passphrase = {
  name: 'passphrase',
  type: 'text',
  small: true,
  optional: true,
  help: 'passphrase.help',
}
const path = { name: 'path', type: 'line', optional: true, placeholder: "m/84'/0'/0'/0" }
const wordLanguage = {
  name: 'language',
  type: 'select',
  options: () => [['', t('language.auto')], ...Object.entries(LANGUAGES)],
}
const effort = () => [
  { name: 'threads', type: 'number', initial: Math.max(1, state.cpus - 1), help: 'threads.help' },
  { name: 'maxEta', type: 'number', initial: 168, help: 'maxEta.help' },
  { name: 'saveMemory', type: 'check' },
]
const skip = { name: 'skip', type: 'number', initial: 0, help: 'skip.help' }

const FORMS = {
  wallet: () => ({
    fields: [
      { name: 'source', type: 'choices', options: ['extract', 'file'] },
      { type: 'extractGuide', show: (v) => v.source !== 'file' },
      { name: 'extract', type: 'text', small: true, show: (v) => v.source !== 'file' },
      {
        name: 'walletFile',
        type: 'file',
        inspect: true,
        help: 'walletFile.help',
        show: (v) => v.source === 'file',
      },
      ...candidates(),
    ],
    more: [...effort(), skip],
  }),
  seed: () => ({
    fields: [
      wallets('bip39', 'aezeed', 'electrum2', 'electrum1', ...COINS, 'ripple'),
      words('words.seed'),
      length,
      ...target('target.help'),
      passphrase,
      {
        name: 'mistakes',
        type: 'select',
        options: () => [
          ['', t('mistakes.auto')],
          ...[1, 2, 3, 4].map((n) => [n, t('mistakes.count', { n })]),
        ],
        help: 'mistakes.help',
      },
      { name: 'swapped', type: 'check' },
    ],
    more: [wordLanguage, path, ...effort(), { ...skip, show: (v) => v.mistakes }],
  }),
  order: () => ({
    note: 'order.limits',
    fields: [
      wallets('bip39', 'aezeed', 'electrum2'),
      words('words.order'),
      ...target('target.help'),
      passphrase,
    ],
    more: [length, wordLanguage, path, ...effort(), skip],
  }),
  passphrase: () => ({
    fields: [
      wallets('bip39', 'electrum2', ...COINS),
      words('words.passphrase'),
      ...target('target.passphrase'),
      ...candidates('passphrases'),
    ],
    more: [wordLanguage, path, ...effort(), skip],
  }),
  bip38: () => ({
    note: 'bip38.speed',
    fields: [
      { name: 'key', type: 'line', placeholder: '6P…' },
      {
        name: 'coin',
        type: 'select',
        options: () => [
          ['bitcoin', 'Bitcoin'],
          ['litecoin', 'Litecoin'],
          ['dash', 'Dash'],
        ],
      },
      ...candidates(),
    ],
    more: [...effort(), skip],
  }),
  expert: () => ({
    note: 'expert.limits',
    fields: [
      { name: 'tool', type: 'choices', options: ['password', 'seed'] },
      { name: 'args', type: 'text', help: 'args.help' },
      { name: 'files', type: 'files' },
    ],
    more: [],
  }),
  selftest: () => ({ fields: [], more: [] }),
}

function fieldLabel(name) {
  if (name !== 'passwords') return name || ''
  if (usesTokens(drafts[mode] || {})) return 'tokens'
  return mode === 'passphrase' ? 'passphrases' : name
}

const PRIVATE = {
  autocomplete: 'off',
  autocapitalize: 'off',
  autocorrect: 'off',
  spellcheck: false, // some browsers send texts to a server to check them
  'data-gramm': 'false',
}

/** Each builder returns the input element(s) of one field. */
const INPUTS = {
  line: (f, v) =>
    h('input', {
      ...PRIVATE,
      type: 'text',
      value: v[f.name] ?? '',
      placeholder: f.placeholder || '',
      oninput: (e) => change(f.name, e.target.value),
    }),
  text: (f, v) =>
    h('textarea', {
      ...PRIVATE,
      rows: f.small ? 2 : 5,
      value: v[f.name] ?? '',
      style: f.small ? 'min-height:0' : null,
      oninput: (e) => change(f.name, e.target.value),
    }),
  number: (f, v) =>
    h('input', {
      type: 'number',
      min: 0,
      inputMode: 'numeric',
      value: v[f.name] ?? f.initial,
      oninput: (e) => change(f.name, e.target.value),
    }),
  select: (f, v) => {
    const node = h('select', { onchange: (e) => change(f.name, e.target.value) })
    const fillOptions = () => {
      const wanted = String(v[f.name] ?? '')
      node.replaceChildren(
        ...f.options(v).map(([value, label]) => h('option', { value }, String(label))),
      )
      node.value = [...node.options].some((o) => o.value === wanted) ? wanted : node[0].value
      if (f.name in v) v[f.name] = node.value
    }
    fillOptions()
    if (f.options.length) node.update = fillOptions // options depend on other fields
    return node
  },
  choices: (f, v) =>
    h(
      'div',
      { className: 'choices', role: 'radiogroup', ariaLabel: t(f.name) },
      f.options.map((option) =>
        h(
          'label',
          {},
          h('input', {
            type: 'radio',
            name: f.name,
            checked: (v[f.name] || f.options[0]) === option,
            onchange: () => change(f.name, option),
          }),
          h('span', {}, t(`${f.name}.${option}`)),
        ),
      ),
    ),
  checks: (f, v) =>
    h(
      'div',
      { className: 'checks' },
      f.options.map((option) =>
        checkbox(t(`${f.name}.${option}`), v[f.name]?.includes(option), (checked) => {
          const others = (v[f.name] || []).filter((other) => other !== option)
          change(f.name, checked ? [...others, option] : others)
        }),
      ),
    ),
  check: (f, v) => checkbox(t(f.name), v[f.name], (checked) => change(f.name, checked)),
  file: fileInput,
  files: filesInput,
  extractGuide,
}

const checkbox = (label, checked, onchange) =>
  h(
    'label',
    { className: 'check' },
    h('input', { type: 'checkbox', checked: !!checked, onchange: (e) => onchange(e.target.checked) }),
    h('span', {}, label),
  )

function filePicker(onfile, onerror) {
  const input = h('input', {
    type: 'file',
    hidden: true,
    onchange: async () => {
      const [file] = input.files
      if (!file) return
      choose.disabled = true
      choose.textContent = t('file.loading')
      try {
        const query = new URLSearchParams({ name: file.name })
        await onfile(await json('api/files?' + query, file, true))
      } catch (error) {
        onerror(explain(error))
      }
      input.value = ''
      choose.disabled = false
      choose.textContent = t('file.choose')
    },
  })
  const choose = button(t('file.choose'), () => input.click())
  return h('div', {}, input, choose)
}

function fileInput(f, v) {
  const box = h('div', { className: 'group' })
  const known = h('div', { className: 'help' })
  const inspect = async (id) => {
    const info = await json('api/files/inspect', { id })
    const key = info.wallet ? 'file.known' : 'file.unknown'
    known.replaceChildren(...rich(t(key, { wallet: info.wallet })))
  }
  const draw = (problem) => {
    const file = state.files.find((item) => item.id === v[f.name])
    known.replaceChildren(...(problem ? [problem] : []))
    if (!file) {
      const picked = async (uploaded) => {
        state.files.push(uploaded)
        change(f.name, uploaded.id)
        draw()
      }
      return box.replaceChildren(filePicker(picked, draw), known)
    }
    const remove = button(t('file.remove'), async () => {
      state.files = state.files.filter((item) => item !== file)
      change(f.name, null)
      draw()
      await api('api/files/delete', { id: file.id }).catch(() => {})
    })
    box.replaceChildren(h('div', { className: 'file' }, file.name, remove), known)
    if (f.inspect) inspect(file.id).catch((error) => known.replaceChildren(explain(error)))
  }
  draw()
  return box
}

function filesInput() {
  const box = h('div', { className: 'group' })
  const draw = (problem) => {
    const rows = state.files.map((file) => {
      const remove = button(t('file.remove'), async () => {
        try {
          await api('api/files/delete', { id: file.id })
          state.files = state.files.filter((item) => item !== file)
          draw()
        } catch (error) {
          draw(explain(error))
        }
      })
      return h('div', { className: 'file' }, h('code', {}, file.name), remove)
    })
    const add = filePicker(async (uploaded) => {
      state.files.push(uploaded)
      draw()
    }, draw)
    box.replaceChildren(...rows, add, h('div', { className: 'help' }, problem || ''))
  }
  draw()
  return box
}

function extractGuide() {
  const command = h('code', {})
  const extra = h('p', { hidden: true })
  const select = h(
    'select',
    { ariaLabel: t('extract.tool') },
    EXTRACTS.map(([label], i) => h('option', { value: i }, label)),
  )
  const update = () => {
    const [, script, file, note] = EXTRACTS[select.value]
    command.textContent = `python3 extract-${script}.py ${file}`
    extra.hidden = !note
    extra.replaceChildren(...(note ? rich(t(note)) : []))
  }
  select.addEventListener('change', update)
  update()
  const [first, second, third] = t('extract.steps')
  const download = h(
    'a',
    { className: 'btn', href: 'extract-scripts.zip', download: 'btcrecover-extract-scripts.zip' },
    t('extract.download'),
  )
  return h(
    'div',
    { className: 'group' },
    h('span', { className: 'label' }, t('extract.tool')),
    select,
    h(
      'div',
      { className: 'note' },
      list(
        [
          [...rich(first), h('div', { style: 'margin:6px 0' }, download)],
          [...rich(second), h('div', { style: 'margin:6px 0' }, command)],
          rich(third),
        ],
        'ol',
      ),
      extra,
    ),
    h('p', { className: 'help' }, t('extract.missing')),
  )
}

let onChange = () => {}
function change(name, value) {
  drafts[mode][name] = value
  onChange()
}

function field(f, v) {
  const input = INPUTS[f.type](f, v)
  const label = f.label || f.name
  const plain = !['check', 'extractGuide'].includes(f.type)
  const direct = ['line', 'text', 'number', 'select'].includes(f.type)
  const id = 'field-' + label
  if (direct) input.id = id
  const caption = plain && t(label) + (f.optional ? ` (${t('optional')})` : '')
  const node = h(
    'div',
    { className: 'group' },
    plain && h(direct ? 'label' : 'span', { className: 'label', htmlFor: id }, caption),
    input,
    f.help && h('p', { className: 'help' }, rich(t(f.help))),
    f.more && h('details', {}, h('summary', {}, t(f.more[0])), list(t(f.more[1]))),
  )
  node.update = () => {
    node.hidden = !!f.show && !f.show(v)
    input.update?.()
  }
  return node
}

function showForm() {
  view = 'form'
  const v = (drafts[mode] ??= {})
  const form = FORMS[mode]()
  const fields = form.fields.map((f) => field(f, v))
  const more = form.more.map((f) => field(f, v))
  const problem = h('p', { className: 'error', role: 'alert', hidden: true })
  const start = button(t(mode === 'selftest' ? 'start.selftest' : 'start'), submit, true)
  onChange = () => [...fields, ...more].forEach((node) => node.update())
  onChange()

  async function submit() {
    const values = { mode }
    for (const f of [...form.fields, ...form.more]) {
      if (f.name && f.name !== 'files' && (!f.show || f.show(v))) values[f.name] = v[f.name]
    }
    values.allowNetwork = v.allowNetwork
    start.disabled = true
    problem.hidden = true
    try {
      state = await json('api/job', values)
      showJob()
    } catch (error) {
      problem.textContent = explain(error)
      problem.hidden = false
      start.disabled = false
      const input = document.getElementById('field-' + fieldLabel(error.field))
      if (input?.closest('details')) input.closest('details').open = true
      input?.focus()
    }
  }

  const consent =
    !state.network &&
    checkbox(t('allowNetwork'), v.allowNetwork, (checked) => change('allowNetwork', checked))
  page(
    button('← ' + t('back'), showHome),
    h(
      'section',
      { className: 'card' },
      h('h2', {}, t('mode.' + mode)),
      h('p', { className: 'muted' }, t(`mode.${mode}.text`)),
      form.note && h('p', { className: 'note' }, t(form.note)),
      fields,
      more.length > 0 && h('details', {}, h('summary', {}, t('more')), more),
      consent,
      problem,
      start,
    ),
  )
}

// --- home and login ---

function page(...content) {
  refresh = null
  const wipe = async () => {
    if (!confirm(t('wipe.confirm'))) return
    try {
      await api('api/wipe', {})
    } catch (error) {
      if (state) alert(explain(error))
      return
    }
    sessionStorage.removeItem(TOKEN)
    for (const name of Object.keys(drafts)) delete drafts[name]
    state = null
    showLogin(t('wipe.done'))
  }
  const toggle = button(t('switch'), () => {
    language = language === 'de' ? 'en' : 'de'
    localStorage.setItem(LANGUAGE, language)
    redraw()
  })
  document.documentElement.lang = language
  document.title = 'BTCRecover'
  const plain = location.protocol === 'http:' && !/(^localhost|^127\.|\.onion$)/.test(location.hostname)
  const badge = (key) => h('span', { className: 'badge' }, t(key))
  root.replaceChildren(
    h(
      'header',
      {},
      h('h1', {}, 'BTC', h('span', {}, 'Recover')),
      h('div', { className: 'links' }, toggle, state && button(t('wipe'), wipe)),
    ),
    h(
      'div',
      { className: 'status' },
      plain && badge('status.http'),
      state && (state.network ? h('span', {}, t('status.network')) : badge('status.network_off')),
      state && (state.ram ? h('span', {}, t('status.ram')) : badge('status.ram_off')),
      state?.swap && badge('status.swap'),
    ),
    h('main', { className: 'view' }, content),
    h('footer', {}, `Built with 🧡 by BitUcation · ${t('footer')} · BTCRecover 1.13.0`),
  )
  scrollTo(0, 0)
}

function redraw() {
  if (!state) return showLogin()
  if (view === 'form') return showForm()
  return view === 'job' && state.job ? showJob() : showHome()
}

function showLogin(message) {
  state = null
  clearTimeout(timer)
  const password = h('input', { type: 'password', id: 'password', autocomplete: 'current-password' })
  const problem = h('p', { className: 'error', role: 'alert', hidden: !message }, message || '')
  const submit = async (event) => {
    event.preventDefault()
    try {
      const { token } = await json('api/login', { password: password.value })
      sessionStorage.setItem(TOKEN, token)
      await start()
    } catch (error) {
      problem.textContent = explain(error)
      problem.hidden = false
      password.select()
    }
  }
  page(
    h(
      'form',
      { className: 'card', onsubmit: submit },
      h(
        'div',
        { className: 'group' },
        h('label', { className: 'label', htmlFor: 'password' }, t('login.password')),
        password,
        h('p', { className: 'help' }, t('login.help')),
      ),
      problem,
      h('button', { className: 'btn main' }, t('login.button')),
    ),
  )
  password.focus()
}

function showHome() {
  view = 'home'
  const job = state.job
  const last =
    job &&
    h(
      'div',
      { className: 'file card' },
      t('job.last', { outcome: t('outcome.' + (job.outcome || 'running')) }),
      button(t('job.view'), showJob),
    )
  const choices = MODES.map((name) =>
    h(
      'button',
      {
        type: 'button',
        className: 'mode',
        onclick: () => {
          mode = name
          showForm()
        },
      },
      h('strong', {}, t('mode.' + name)),
      h('span', {}, t(`mode.${name}.text`)),
    ),
  )
  page(
    last,
    h('div', { className: 'note card' }, h('strong', {}, t('safety.title')), list(t('safety.items'))),
    h('h2', { style: 'margin:24px 0 12px' }, t('home.title')),
    h('div', { className: 'modes' }, choices),
  )
}

// --- search ---

function showJob() {
  view = 'job'
  mode = state.job.mode
  const finished = !!state.job.outcome
  const parts = finished ? finishedJob(state.job) : runningJob()
  const log = h('div', { className: 'log', tabIndex: 0 })
  const updateLog = () => {
    const atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 8
    const text = state.job.log.join('\n')
    if (log.textContent !== text) log.textContent = text
    if (atEnd) log.scrollTop = log.scrollHeight
  }
  updateLog()
  page(
    h(
      'section',
      { className: 'card' },
      parts.content,
      h('details', {}, h('summary', {}, t('job.log')), log),
    ),
    finished && button(t('job.new'), showHome),
  )
  refresh = () => {
    if (!!state.job.outcome !== finished) return showJob()
    parts.update?.()
    updateLog()
  }
  poll()
}

function runningJob() {
  const activity = h('p', { role: 'status' })
  const fillBar = h('div', { style: 'width:0' })
  const bar = h('div', { className: 'bar', hidden: true }, fillBar)
  const numbers = h('div', { className: 'numbers' })
  const stop = button(t('job.stop'), async () => {
    stop.disabled = true
    state = await json('api/job/stop', {}).catch(() => state)
    refresh?.()
  })
  const update = () => {
    const job = state.job
    const steps = [t(job.stopping ? 'job.stopping' : 'activity.' + job.activity)]
    if (job.step[1] > 1) steps.push(t('job.phase', { n: job.step[0], of: job.step[1] }))
    else if (job.phase) steps.push(t('job.phase', { n: job.phase[0], of: job.phase[1] }))
    activity.textContent = steps.join(' ')
    const share = job.total && job.done != null ? job.done / job.total : null
    bar.hidden = share == null
    fillBar.style.width = `${Math.max(1, (share || 0) * 100)}%`
    document.title = share == null ? 'BTCRecover' : `${Math.floor(share * 100)} % · BTCRecover`
    const tried =
      job.done == null
        ? null
        : job.total
          ? t('job.of', { n: number(job.done), of: number(job.total) })
          : number(job.done)
    const values = [
      ['job.tried', tried],
      ['job.rate', job.rate && number(job.rate, job.rate < 100 ? 1 : 0)],
      ['job.eta', job.eta && duration(job.eta)],
      ['job.elapsed', duration(job.now - job.started)],
    ]
    numbers.replaceChildren(
      ...values
        .filter(([, value]) => value)
        .map(([key, value]) =>
          h('div', {}, h('span', { className: 'label' }, t(key)), h('b', {}, value)),
        ),
    )
  }
  update()
  const content = [
    h('h2', {}, t('mode.' + mode)),
    activity,
    bar,
    numbers,
    h('p', { className: 'help' }, t('job.background')),
    stop,
  ]
  return { content, update }
}

async function editInputs() {
  drafts[mode] = await json('api/job/form')
  showForm()
}

function finishedJob(job) {
  const edit = button(t('job.edit'), editInputs)
  const title = h('h2', {}, t('outcome.' + job.outcome))
  const content = [title, h('p', { className: 'muted' }, t('mode.' + job.mode))]
  if (job.outcome === 'found') {
    content.push(...foundSecret(job))
  } else if (job.outcome === 'not_found') {
    const n = drafts[mode]?.addrLimit || 10
    if (job.hint) content.push(h('p', { className: 'error' }, t('hint.' + job.hint)))
    content.push(list(tips(n)), edit)
  } else if (job.outcome === 'interrupted') {
    if (job.resumeAt) {
      const resume = async () => {
        const form = { ...(await json('api/job/form')), skip: job.resumeAt }
        state = await json('api/job', form)
        showJob()
      }
      content.push(
        h('p', {}, t('interrupted.at', { n: number(job.resumeAt) })),
        h('div', { className: 'buttons' }, button(t('job.resume'), resume, true), edit),
      )
    } else {
      if (!job.resumable && mode !== 'selftest') content.push(h('p', {}, t('interrupted.restart')))
      if (mode !== 'selftest') content.push(edit)
    }
  } else if (job.outcome === 'error') {
    if (job.hint) content.push(h('p', { className: 'error' }, t('hint.' + job.hint)))
    if (job.message) content.push(h('div', { className: 'log' }, job.message))
    content.push(edit)
  }
  if (job.checks.length) content.push(checkTable(job.checks))
  if (job.outputs.length) content.push(outputs(job.outputs))
  return { content }
}

function foundSecret(job) {
  const secret = job.secret || t('found.empty')
  const box = h('div', { className: 'secret' }, '•'.repeat(12))
  let visible = false
  const show = button(t('found.show'), () => {
    visible = !visible
    box.textContent = visible ? secret : '•'.repeat(12)
    show.textContent = t(visible ? 'found.hide' : 'found.show')
  })
  const copy = button(t('found.copy'), async () => {
    try {
      await navigator.clipboard.writeText(job.secret)
      copy.textContent = t('found.copied')
    } catch {
      if (!visible) show.click() // no clipboard without https: select it by hand
      getSelection().selectAllChildren(box)
    }
  })
  const donate = [
    ['3rdIteration', 'BTC', '37N7B7sdHahCXTcMJgEnHz7YmiR4bEqCrS'],
    ['Gurnec', 'BTC', '3Au8ZodNHPei7MQiSVAWb7NB2yqsb48GW4'],
  ]
  return [
    box,
    h('div', { className: 'buttons' }, show, job.secret && copy),
    job.path && h('p', { className: 'help' }, rich(t('found.path', { path: job.path }))),
    list(t('found.next'), 'ol'),
    h(
      'details',
      {},
      h('summary', {}, t('found.thanks')),
      donate.map(([who, coin, address]) => h('p', {}, `${who}, ${coin}: `, h('code', {}, address))),
    ),
  ]
}

const checkTable = (checks) =>
  h(
    'table',
    {},
    checks.map(({ label, ok, rate }) =>
      h(
        'tr',
        {},
        h('td', {}, t('check.' + label)),
        h('td', {}, ok ? (rate ? number(rate, rate < 100 ? 1 : 0) : '✓') : t('check.failed')),
      ),
    ),
  )

const outputs = (files) =>
  h(
    'div',
    { className: 'group' },
    h('span', { className: 'label' }, t('job.outputs')),
    files.map(({ name }) =>
      h(
        'div',
        { className: 'file' },
        name,
        button('↓', async () => {
          const response = await api('api/job/output?' + new URLSearchParams({ name }))
          const url = URL.createObjectURL(await response.blob())
          h('a', { href: url, download: name }).click()
          setTimeout(() => URL.revokeObjectURL(url), 10000)
        }),
      ),
    ),
  )

function poll() {
  clearTimeout(timer)
  if (!state || state.job?.outcome || !state.job) return
  timer = setTimeout(async () => {
    try {
      const files = state.files
      state = { ...(await json('api/state')), files }
      refresh?.()
    } catch (error) {
      if (error.code === 'login') return
    }
    poll()
  }, 1000)
}

async function start() {
  state = await json('api/state')
  if (state.job && !state.job.outcome) showJob()
  else showHome()
}

if (sessionStorage.getItem(TOKEN)) start().catch(() => state || showLogin())
else showLogin()
