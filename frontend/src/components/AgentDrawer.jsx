import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, timeAgo } from '../api.js'
import { Icon } from './ui.jsx'
import { t } from '../i18n.js'

export function RichText({ text }) {
  return text.replace(/^#+\s*/gm, '').split(/\*\*(.+?)\*\*/g).map((part, index) => (index % 2 ? <b key={index}>{part}</b> : part))
}

export function Quiz({ quiz }) {
  const [picked, setPicked] = useState({})
  const score = quiz.filter((item, index) => picked[index] === item.answer).length

  return (
    <div className="quiz">
      {quiz.map((item, index) => (
        <div key={index} className="quiz-item">
          <p>{index + 1}. {item.question}</p>
          <div className="quiz-options">
            {item.options.map((option, optionIndex) => {
              const answered = picked[index] !== undefined
              let state = ''
              if (answered && optionIndex === item.answer) state = 'right'
              else if (answered && optionIndex === picked[index]) state = 'wrong'
              return (
                <button key={optionIndex} className={`quiz-option ${state}`} disabled={answered} onClick={() => setPicked({ ...picked, [index]: optionIndex })}>
                  {option}
                </button>
              )
            })}
          </div>
        </div>
      ))}
      {Object.keys(picked).length === quiz.length && <p className="quiz-score">{t("Результат:")} {score} {t("з")} {quiz.length}</p>}
    </div>
  )
}

function Draft({ draft, courseId }) {
  const [state, setState] = useState('')

  async function publish() {
    setState('busy')
    await api(`/courses/${courseId}/announcements`, { method: 'POST', body: draft })
      .then(() => setState('done')).catch((err) => setState(err.message))
  }

  return (
    <div className="agent-draft">
      <span className="muted small">{t("Чернетка оголошення")}</span>
      <b>{draft.title}</b>
      <div>{draft.body}</div>
      {state === 'done'
        ? <span className="badge">{t("Опубліковано")}</span>
        : <button className="btn sm" disabled={state === 'busy'} onClick={publish}>{t("Опублікувати")}</button>}
      {state && !['busy', 'done'].includes(state) && <p className="error">{state}</p>}
    </div>
  )
}

function SaveToNotes({ text, materialId }) {
  const [state, setState] = useState('')

  async function save() {
    setState('busy')
    await api(`/materials/${materialId}/note/append`, { method: 'POST', body: { text } })
      .then((result) => setState(t("Збережено в нотатки «{title}»", { title: result.material })))
      .catch((err) => setState(err.message))
  }

  if (state && state !== 'busy') return <span className="muted small">{state}</span>
  return <button className="link-btn small" disabled={state === 'busy'} onClick={save}><Icon name="edit" size={13} /> {t("Зберегти в нотатки")}</button>
}

function Message({ message, courseId, materialId }) {
  const extra = message.extra || {}
  const noteTarget = materialId || message.sources?.[0]?.id
  return (
    <div className={message.role === 'user' ? 'agent-msg mine' : 'agent-msg'}>
      <div className={extra.error ? 'agent-bubble agent-error' : 'agent-bubble'}>
        <div className="agent-text"><RichText text={message.text} /></div>
        {extra.quiz && <Quiz quiz={extra.quiz} />}
        {extra.draft && <Draft draft={extra.draft} courseId={courseId} />}
        {message.extra?.link && <Link to={message.extra.link} className="btn sm secondary" style={{ marginTop: 8 }}>{t("Відкрити картки")}</Link>}
        {message.role === 'assistant' && !extra.error && !extra.quiz && noteTarget && message.text.length > 80 && (
          <div style={{ marginTop: 6 }}><SaveToNotes text={message.text} materialId={noteTarget} /></div>
        )}
        {message.sources?.length > 0 && (
          <div className="agent-sources">
            {message.sources.map((source, index) => <Link key={index} to={`/materials/${source.id}`} className="source-chip">{source.title}</Link>)}
          </div>
        )}
      </div>
      <span className="agent-time">
        {timeAgo(message.created_at)}
        {extra.tools?.length > 0 && <> · {t("використано:")} {extra.tools.map((name) => t(name)).join(', ')}</>}
        {extra.demo && <> · {t("демо-режим")}</>}
      </span>
    </div>
  )
}

const STUDENT_SHORTCUTS = [
  [t("Конспект цієї лекції"), t("Зроби конспект"), true],
  [t("Тест за матеріалом"), t("Перевір мене тестом"), true],
  [t("Зробити картки"), t("Зроби картки"), true],
  [t("Мої дедлайни"), t("Які в мене дедлайни?"), false],
  [t("Мої оцінки"), t("Яка в мене оцінка?"), false],
]
const TEACHER_SHORTCUTS = [
  [t("Хто відстає"), t("Хто з групи відстає і чому?"), false],
  [t("Що не перевірено"), t("Які роботи ще не перевірені?"), false],
  [t("Статистика лаб"), t("Покажи статистику по лабораторних"), false],
  [t("Питання групи"), t("Які питання група ставить найчастіше?"), false],
  [t("Тест для пари"), t("Склади тест за цією лекцією"), true],
]

export default function AgentDrawer({ courseId, materialId = null, teacher = false }) {
  const SHORTCUTS = teacher ? TEACHER_SHORTCUTS : STUDENT_SHORTCUTS
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => api(`/courses/${courseId}/agent`).then(setMessages)

  useEffect(() => {
    if (open) load()
  }, [open, courseId])

  async function send(message) {
    if (!message.trim() || busy) return
    setText('')
    setBusy(true)
    setMessages([...messages, { role: 'user', text: message, created_at: new Date() }])
    try {
      await api(`/courses/${courseId}/agent`, { method: 'POST', body: { message, material_id: materialId } })
      await load()
    } catch (err) {
      setMessages([...messages, { role: 'assistant', text: err.message, created_at: new Date() }])
    }
    setBusy(false)
  }

  async function clear() {
    await api(`/courses/${courseId}/agent`, { method: 'DELETE' })
    setMessages([])
  }

  if (!open) return <button className="agent-fab" onClick={() => setOpen(true)}><Icon name="sparkle" size={18} />{t("AI-помічник")}</button>

  return (
    <aside className="agent-drawer" aria-label={t("AI-помічник")}>
      <header className="agent-head">
        <div>
          <strong>{t("AI-помічник")}</strong>
          <div className="muted small">{t("Відповідає за матеріалами курсу, записами лекцій і вашими даними")}</div>
        </div>
        <div className="row-actions">
          {messages.length > 0 && <button className="icon-btn" title={t("Очистити розмову")} onClick={clear}><Icon name="trash" size={16} /></button>}
          <button className="icon-btn" title={t("Закрити")} onClick={() => setOpen(false)}><Icon name="x" size={18} /></button>
        </div>
      </header>
      <div className="agent-body">
        {messages.length === 0 && (
          <div className="agent-empty">
            <p><b>{t("Чим допомогти?")}</b></p>
            <p className="muted">{teacher
              ? t("Спитайте, хто відстає, що не перевірено, які питання ставить група, або попросіть тест чи чернетку оголошення. Відповідаю за матеріалами курсу, файлами й записами лекцій.")
              : t("Спитайте про лекцію, попросіть конспект, тест або картки. Я шукаю у матеріалах, файлах і записах лекцій і знаю ваші дедлайни й оцінки.")}</p>
          </div>
        )}
        {messages.map((message, index) => <Message key={index} message={message} courseId={courseId} materialId={materialId} />)}
        {busy && <div className="agent-msg"><div className="agent-bubble muted">{t("Думаю…")}</div></div>}
        <div ref={(end) => end?.scrollIntoView({ block: 'nearest' })} />
      </div>
      <div className="chips">
        {SHORTCUTS.filter(([, , needsMaterial]) => materialId || !needsMaterial).map(([label, message]) => (
          <button key={label} className="chip-btn" disabled={busy} onClick={() => send(message)}>{label}</button>
        ))}
      </div>
      <form className="agent-form" onSubmit={(event) => { event.preventDefault(); send(text) }}>
        <input className="input" placeholder={t("Запитайте про цей курс…")} value={text} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="btn" disabled={!text.trim() || busy}><Icon name="send" size={16} /></button>
      </form>
    </aside>
  )
}
