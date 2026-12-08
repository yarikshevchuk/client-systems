import { useEffect, useState } from 'react'
import { api, download, plural, timeAgo } from '../api.js'
import { useLive } from '../live.js'
import { Avatar, Choice, EditBox, Empty, Icon, Loading, MessageActions } from './ui.jsx'
import { t } from '../i18n.js'

function sendMessage(courseId, channel, text, file, parentId = null) {
  if (!file) return api(`/courses/${courseId}/messages`, { method: 'POST', body: { channel, text, parent_id: parentId } })
  const form = new FormData()
  form.append('channel', channel)
  form.append('text', text)
  form.append('file', file)
  if (parentId) form.append('parent_id', parentId)
  return api(`/courses/${courseId}/messages/file`, { method: 'POST', body: form })
}

function Composer({ placeholder, button = t("Надіслати"), onSend }) {
  const [text, setText] = useState('')
  const [file, setFile] = useState(null)

  async function submit(event) {
    event.preventDefault()
    await onSend(text, file).catch((err) => alert(err.message))
    setText('')
    setFile(null)
  }

  return (
    <form className="composer" onSubmit={submit}>
      <label className="icon-btn" title={t("Прикріпити файл")}>
        <Icon name="upload" size={18} />
        <input type="file" hidden onChange={(e) => setFile(e.target.files[0])} />
      </label>
      <div className="grow">
        <input className="input" placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} />
        {file && <span className="file-chip"><Icon name="file" size={14} />{file.name}<button type="button" className="link-btn" onClick={() => setFile(null)}>×</button></span>}
      </div>
      <button type="submit" className="btn" disabled={!text.trim() && !file}><Icon name="send" size={16} />{button}</button>
    </form>
  )
}

// Edit (author only) and delete (author or teacher) for course messages
function useMessageEditing({ user, canManage, reload }) {
  const [editing, setEditing] = useState(null)

  async function save(message, text) {
    await api(`/messages/${message.id}`, { method: 'PATCH', body: { text } })
    setEditing(null)
    reload()
  }

  async function remove(message) {
    await api(`/messages/${message.id}`, { method: 'DELETE' })
    reload()
  }

  const editor = (message) => editing === message.id && (
    <EditBox text={message.text} onSave={(text) => save(message, text)} onCancel={() => setEditing(null)} />
  )
  const actions = (message) => editing !== message.id && (
    <MessageActions onEdit={message.user_id === user.id ? () => setEditing(message.id) : null}
      onDelete={message.user_id === user.id || canManage ? () => remove(message) : null} />
  )
  return { editor, actions }
}

function MessageBody({ message, editor, children }) {
  return (
    <>
      <div className="head">
        <strong>{message.author}</strong>
        {message.role === 'teacher' && <span className="badge accent">{t("Викладач")}</span>}
        <span>{timeAgo(message.created_at)}{message.edited_at && ` · ${t("змінено")}`}</span>
        {message.accepted && <span className="badge ok"><Icon name="check" size={12} />{t("Прийнята відповідь")}</span>}
        {children}
      </div>
      {editor || <div className="body">{message.text}</div>}
      {message.file_name && (
        <button className="file-chip" onClick={() => download(`/messages/${message.id}/file`, message.file_name)}><Icon name="file" size={14} />{message.file_name}</button>
      )}
    </>
  )
}

function Questions({ courseId, messages, user, canManage, reload }) {
  const [filter, setFilter] = useState('all')
  const [replyTo, setReplyTo] = useState(null)
  const questions = messages.filter((m) => !m.parent_id).reverse()
  const shown = questions.filter((q) => filter === 'all' || (filter === 'open') !== q.resolved)

  async function call(path, options) {
    await api(path, options)
    reload()
  }

  async function ask(text, file) {
    await sendMessage(courseId, 'qa', text, file)
    reload()
  }

  async function reply(question, text, file) {
    await sendMessage(courseId, 'qa', text, file, question.id)
    setReplyTo(null)
    reload()
  }

  const { editor, actions } = useMessageEditing({ user, canManage, reload })

  return (
    <>
      <div className="card">
        <div className="card-title">
          <span className="icon-wrap"><Icon name="help" size={16} /></span>
          <h2>{t("Поставити питання")}</h2>
        </div>
        <Composer placeholder={t("Що ви хочете дізнатися?")} button={t("Опублікувати питання")} onSend={ask} />
      </div>
      <div className="row between wrap" style={{ margin: '20px 0 12px' }}>
        <h2>{questions.length} {plural(questions.length, t("питання"), t("питання"), t("питань"))}</h2>
        <Choice value={filter} onChange={setFilter} options={[['all', t("Усі")], ['open', t("Відкриті")], ['resolved', t("З відповіддю")]]} />
      </div>
      {shown.length === 0 && <Empty icon="chat">{t("Тут немає питань.")}</Empty>}

      {shown.map((question) => (
        <article className={question.resolved ? 'card thread resolved' : 'card thread'} key={question.id}>
          <div className="msg">
            <Avatar name={question.author} />
            <div className="grow">
              <MessageBody message={question} editor={editor(question)}>
                {question.resolved ? <span className="badge ok"><Icon name="check" size={12} />{t("Є відповідь")}</span> : <span className="badge warn">{t("Відкрите")}</span>}
              </MessageBody>
            </div>
            {actions(question)}
          </div>
          <div className="replies">
            {messages.filter((m) => m.parent_id === question.id).map((answer) => (
              <div className={answer.accepted ? 'msg reply accepted' : 'msg reply'} key={answer.id}>
                <Avatar name={answer.author} size={30} />
                <div className="grow"><MessageBody message={answer} editor={editor(answer)} /></div>
                <div className="row">
                  {(question.user_id === user.id || canManage) && (
                    <button className="btn ghost sm" onClick={() => call(`/messages/${answer.id}/accept`, { method: 'POST' })}>{answer.accepted ? t("Зняти позначку") : t("Прийняти")}</button>
                  )}
                  {actions(answer)}
                </div>
              </div>
            ))}
          </div>
          {replyTo === question.id
            ? <Composer placeholder={t("Напишіть відповідь…")} button={t("Відповісти")} onSend={(text, file) => reply(question, text, file)} />
            : <button className="btn ghost sm" onClick={() => setReplyTo(question.id)}><Icon name="chat" size={14} />{t("Відповісти")}</button>}
        </article>
      ))}
    </>
  )
}

function Chat({ courseId, channel, messages, user, canManage, reload }) {
  async function send(text, file) {
    await sendMessage(courseId, channel.id, text, file)
    reload()
  }

  const { editor, actions } = useMessageEditing({ user, canManage, reload })

  return (
    <div className="card">
      <div className="channel-head"><b># {channel.title}</b><span className="muted small">{channel.hint}</span></div>
      <div className="chat">
        {messages.length === 0 && <Empty icon="chat">{t("У цьому каналі ще немає повідомлень.")}</Empty>}
        {messages.map((message) => (
          <div key={message.id} className="msg">
            <Avatar name={message.author} />
            <div className="bubble"><MessageBody message={message} editor={editor(message)} /></div>
            {actions(message)}
          </div>
        ))}
        <div ref={(end) => end?.scrollIntoView({ block: 'nearest' })} />
      </div>
      <Composer placeholder={t("Написати в # {channel}…", { channel: channel.title })} onSend={send} />
    </div>
  )
}

export default function Discussion({ courseId, user, canManage }) {
  const [channels, setChannels] = useState(null)
  const [channelId, setChannelId] = useState('qa')
  const [messages, setMessages] = useState(null)

  const load = () => api(`/courses/${courseId}/messages?channel=${channelId}`).then(setMessages)

  useEffect(() => {
    api(`/courses/${courseId}/channels`).then(setChannels)
  }, [courseId])

  useEffect(() => {
    setMessages(null)
    load()
  }, [courseId, channelId])

  useLive((event) => {
    if (event.course_id === Number(courseId) || event.message?.course_id === Number(courseId)) load()
  })

  if (!channels || !messages) return <Loading />
  const channel = channels.find((item) => item.id === channelId)
  const props = { courseId, messages, user, canManage, reload: load }

  return (
    <div className="discussion-layout">
      <nav className="channel-list">
        {channels.map((item) => (
          <button key={item.id} className={item.id === channelId ? 'active' : ''} onClick={() => setChannelId(item.id)} title={item.hint}>
            <span className="hash">#</span>{item.title}
          </button>
        ))}
      </nav>
      <div className="channel-main">
        {channelId === 'qa' ? <Questions {...props} /> : <Chat {...props} channel={channel} />}
      </div>
    </div>
  )
}
