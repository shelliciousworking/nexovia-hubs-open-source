(() => {
  const invite = document.getElementById('school-invite-key')
  if (invite && /^#[A-Za-z0-9_-]{43}$/.test(location.hash)) {
    invite.value = location.hash.slice(1)
    history.replaceState(null, '', location.pathname)
  }

  const copy = document.getElementById('copy-private-link')
  copy?.addEventListener('click', async () => {
    const link = document.getElementById('private-link')
    try {
      await navigator.clipboard.writeText(link.value)
      copy.textContent = 'Copied'
    } catch {
      link.focus()
      link.select()
      copy.textContent = 'Select and copy the link'
    }
  })

  for (const input of document.querySelectorAll('[data-draft]')) {
    const key = 'school-draft.' + input.dataset.draft
    try {
      const draft = JSON.parse(sessionStorage.getItem(key))
      if (draft && draft.revision === input.dataset.revision) input.value = draft.text
      else sessionStorage.removeItem(key)
      input.addEventListener('input', () => {
        try {
          sessionStorage.setItem(key, JSON.stringify({revision: input.dataset.revision, text: input.value}))
        } catch { /* The answer can still be handed in directly. */ }
      })
    } catch { /* Private browsers may disable local drafts. */ }
  }

  document.querySelector('form[action="/schools/logout"]')?.addEventListener('submit', () => {
    try {
      for (const key of Object.keys(sessionStorage)) if (key.startsWith('school-draft.')) sessionStorage.removeItem(key)
    } catch { /* Storage is optional. */ }
  })

  const warning = document.querySelector('dialog[open]')
  if (warning?.showModal) {
    warning.close()
    warning.showModal()
  }

  const chat = document.querySelector('[data-school-chat]')
  if (!chat) return
  const status = document.getElementById('chat-status')
  async function refresh() {
    if (document.hidden) return
    try {
      const response = await fetch(chat.dataset.schoolChat, {cache: 'no-store'})
      if (!response.ok) throw new Error()
      const {messages} = await response.json()
      const current = [...chat.children].map(node => Number(node.dataset.id))
      if (current.length !== messages.length || messages.some((m,i) => m.id !== current[i])) {
        const rows = messages.map(m => {
          const li = document.createElement('li')
          li.dataset.id = m.id
          const author = document.createElement('strong')
          author.textContent = m.name + ' · ' + m.role
          li.append(author, document.createTextNode('  ' + m.body))
          if (chat.dataset.staff === '1') {
            const form = document.createElement('form')
            form.method = 'post'
            for (const [name,value] of Object.entries({action:'moderate chat',message:m.id,csrf:chat.dataset.csrf})) {
              const input = document.createElement('input')
              Object.assign(input,{type:'hidden',name,value})
              form.append(input)
            }
            const remove = document.createElement('button')
            remove.textContent = 'Remove'
            form.append(remove)
            li.append(form)
          }
          return li
        })
        chat.replaceChildren(...rows)
      }
      status.textContent = messages.length ? '' : 'No messages yet.'
    } catch { status.textContent = 'Chat is reconnecting.' }
  }
  async function poll() {
    await refresh()
    window.setTimeout(poll, 5000)
  }
  poll()
})()
