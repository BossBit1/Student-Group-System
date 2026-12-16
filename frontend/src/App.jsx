import { useState, useEffect } from 'react'

// Calls the Django API and attaches the login token when we have one.
async function api(path, { token, body } = {}) {
  const res = await fetch('/api' + path, {
    method: body ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Token ' + token } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  })
  let data = {}
  try { data = await res.json() } catch { /* empty response */ }
  return { ok: res.ok, data }
}

function Overview({ d, token, onRecord }) {
  return (<>
    <p>{d.students} students · {d.groups} stable groups · {d.groups_needing_attention} needing attention</p>
    <section className="panel"><h2>Required task status</h2>
      <table><thead><tr><th>Questionnaire / review</th><th>Pending</th><th>Submitted</th><th>Overdue</th></tr></thead>
        <tbody>{d.tasks.map(t => <tr key={t.title}><td>{t.title}</td><td>{t.pending}</td><td>{t.submitted}</td><td>{t.overdue}</td></tr>)}</tbody></table></section>
    <Flags token={token} onRecord={onRecord} />
    <section className="panel"><h2>Needs staff attention</h2>
      {d.issues.map(i => <p key={i.id}>{i.group} · {i.category} · {i.status}</p>)}</section>
  </>)
}

function Groups({ token }) {
  const [data, setData] = useState(null)
  const [msg, setMsg] = useState('')
  const [errors, setErrors] = useState([])
  const [name, setName] = useState('')
  const [semester, setSemester] = useState('2026/27 S1')
  const [picked, setPicked] = useState([])
  const [reason, setReason] = useState({})
  const [addId, setAddId] = useState({})
  const [memberSearch, setMemberSearch] = useState('')

  const load = async () => setData((await api('/staff/groups/', { token })).data)
  useEffect(() => { load() }, [])

  async function finish(r, okMessage) {
    if (r.ok) { setErrors([]); setMsg(okMessage); await load() }
    else { setMsg(''); setErrors(r.data.errors || ['Something went wrong.']) }
    return r.ok
  }
  async function create(e) {
    e.preventDefault()
    const r = await api('/staff/groups/create/', { token, body: { name, semester, members: picked } })
    if (await finish(r, r.data.message)) { setName(''); setPicked([]) }
  }
  async function change(g, action, userId) {
    const r = await api(`/staff/groups/${g.id}/change/`, { token, body: { action, user_id: userId, reason: reason[g.id] || '' } })
    if (await finish(r, 'Membership updated and recorded in history.')) setReason({ ...reason, [g.id]: '' })
  }
  const toggle = id => setPicked(p => p.includes(id) ? p.filter(x => x !== id) : [...p, id])
  const visibleStudents = data?.available.filter(s => s.name.toLowerCase().includes(memberSearch.toLowerCase()) || s.skills.toLowerCase().includes(memberSearch.toLowerCase())) || []
  const allVisiblePicked = visibleStudents.length > 0 && visibleStudents.every(s => picked.includes(s.id))

  async function exportRoster() {
    const response = await fetch('/api/staff/groups/export/', { headers: { Authorization: 'Token ' + token } })
    if (!response.ok) { setErrors(['Could not download the group roster.']); return }
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url; link.download = 'group-roster.csv'; link.click()
    URL.revokeObjectURL(url)
  }

  if (!data) return <p>Loading…</p>
  return (<>
    {msg && <p className="ok" role="status">{msg}</p>}
    {errors.length > 0 && <div className="err" role="alert"><ul>{errors.map(e => <li key={e}>{e}</li>)}</ul></div>}

    <section className="panel"><h2>Group roster</h2><p>Download active student memberships with group, semester, contact, and role details.</p><button type="button" className="sec" onClick={exportRoster}>Export roster CSV</button></section>
    <BulkImport token={token} onImported={load} />

    <section className="panel"><h2>Create stable group</h2>
      <form onSubmit={create}>
        <label htmlFor="gname">Group name *</label>
        <input id="gname" value={name} onChange={e => setName(e.target.value)} />
        <label htmlFor="gsem">Semester *</label>
        <input id="gsem" value={semester} onChange={e => setSemester(e.target.value)} />
        <p><strong id="member-count">Select members · {picked.length} selected</strong></p>
        <label htmlFor="member-search">Find students by name or skill</label>
        <input id="member-search" type="search" value={memberSearch} onChange={e => setMemberSearch(e.target.value)} aria-describedby="member-count" />
        {visibleStudents.length > 0 && <button type="button" className="sec" onClick={() => setPicked(p => allVisiblePicked ? p.filter(id => !visibleStudents.some(s => s.id === id)) : [...new Set([...p, ...visibleStudents.map(s => s.id)])])}>{allVisiblePicked ? 'Clear visible selection' : 'Select visible students'}</button>}
        {data.available.length === 0 && <p>All students are already in a group.</p>}
        {visibleStudents.map(s => (
          <label key={s.id} className="inline"><input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />{s.name}{s.skills ? ` · ${s.skills}` : ''}</label>))}
        <button>Create group</button>
      </form></section>

    <Suggest token={token} onDone={load} />
    {data.groups.map(g => (
      <section className="panel" key={g.id}><h2>{g.name} <small>· {g.semester}</small></h2>
        {g.members.map(m => (
          <div className="row" key={m.id}><span><strong>{m.name}</strong>{m.role ? ` · ${m.role}` : ''}{m.skills ? <><br />Skills: {m.skills}</> : null}</span>
            <button className="sec" onClick={() => change(g, 'remove', m.id)}>Remove</button></div>))}
        <label htmlFor={'r' + g.id}>Reason for change * (needed to add or remove)</label>
        <input id={'r' + g.id} value={reason[g.id] || ''} onChange={e => setReason({ ...reason, [g.id]: e.target.value })} />
        <label htmlFor={'a' + g.id}>Add student</label>
        <select id={'a' + g.id} value={addId[g.id] || ''} onChange={e => setAddId({ ...addId, [g.id]: e.target.value })}>
          <option value="">Choose a student…</option>
          {data.available.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <button className="sec" onClick={() => change(g, 'add', addId[g.id])}>Add to group</button>
        <h3>Membership history (read only)</h3>
        {g.history.map(h => (
          <p key={h.id}><strong>{new Date(h.when).toLocaleDateString('en-GB')} · {h.reason}</strong><br />
            Old: {h.old}<br />New: {h.new}</p>))}
      </section>))}
  </>)
}

function BulkImport({ token, onImported }) {
  const [csv, setCsv] = useState('')
  const [fileName, setFileName] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [errors, setErrors] = useState([])
  async function choose(e) {
    const file = e.target.files?.[0]
    if (!file) return
    setFileName(file.name); setMessage(''); setErrors([])
    try { setCsv(await file.text()) } catch { setCsv(''); setErrors(['Could not read that file.']) }
  }
  async function submit(e) {
    e.preventDefault(); setBusy(true); setErrors([]); setMessage('')
    try {
      const r = await api('/staff/students/import/', { token, body: { csv } })
      if (!r.ok) setErrors(r.data.errors || ['Import failed.'])
      else { setMessage(`${r.data.imported} student account(s) imported.`); setCsv(''); setFileName(''); e.target.reset(); await onImported() }
    } catch { setErrors(['Could not reach the server. No import confirmation was received.']) }
    finally { setBusy(false) }
  }
  return <section className="panel"><h2>Import a student cohort</h2>
    <p>Upload a CSV with columns <code>first_name,last_name,email,student_id,initial_password</code>. Imports are validated as a whole: if a row is invalid or already exists, no accounts are created. Up to 500 students per file.</p>
    <p className="note">Initial passwords are stored as account credentials. Share the CSV securely with students, then remove the file from your device.</p>
    <form onSubmit={submit}>
      <label htmlFor="roster-csv">Student roster CSV *</label>
      <input id="roster-csv" type="file" accept=".csv,text/csv" onChange={choose} required />
      {fileName && <p aria-live="polite">Selected: {fileName} · {csv.split(/\r?\n/).filter(Boolean).length - 1} data row(s)</p>}
      {message && <p className="ok" role="status">{message}</p>}
      {errors.length > 0 && <div className="err" role="alert"><ul>{errors.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
      <button disabled={busy || !csv}>{busy ? 'Importing…' : 'Validate and import cohort'}</button>
    </form>
  </section>
}

const code = id => 'I-' + String(id).padStart(3, '0')

function Issues({ token, prefill }) {
  const [data, setData] = useState(null)
  const [msg, setMsg] = useState('')
  const [errors, setErrors] = useState([])
  const [form, setForm] = useState({ group: '', student: '', category: 'unequal participation', description: '', follow_up: '' })
  const [notes, setNotes] = useState({})
  const [status, setStatus] = useState({})
  const load = async () => setData((await api('/staff/issues/', { token })).data)
  useEffect(() => { load() }, [])
  useEffect(() => { if (prefill) setForm(f => ({ ...f, ...prefill })) }, [prefill])
  const setF = (k, v) => setForm(f => ({ ...f, [k]: v, ...(k === 'group' ? { student: '' } : {}) }))

  async function finish(r, ok) {
    if (r.ok) { setErrors([]); setMsg(ok); await load() }
    else { setMsg(''); setErrors(r.data.errors || ['Something went wrong.']) }
    return r.ok
  }
  async function create(e) {
    e.preventDefault()
    if (await finish(await api('/staff/issues/create/', { token, body: form }), 'Issue recorded.')) setForm(f => ({ ...f, description: '', student: '', follow_up: '' }))
  }
  async function update(i) {
    const r = await api(`/staff/issues/${i.id}/update/`, { token, body: { note: notes[i.id] || '', status: status[i.id] || i.status } })
    if (await finish(r, 'Dated note added.')) setNotes(n => ({ ...n, [i.id]: '' }))
  }

  if (!data) return <p>Loading…</p>
  const members = (data.groups.find(g => String(g.id) === String(form.group)) || { members: [] }).members
  return (<>
    <Messages msg={msg} errors={errors} />
    <section className="panel"><h2>Record an issue</h2>
      <form onSubmit={create}>
        <label htmlFor="ig">Group *</label>
        <select id="ig" value={form.group} onChange={e => setF('group', e.target.value)}>
          <option value="">Choose a group…</option>{data.groups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}</select>
        <label htmlFor="is">Student (optional)</label>
        <select id="is" value={form.student} onChange={e => setF('student', e.target.value)}>
          <option value="">Whole group</option>{members.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
        <label htmlFor="ic">Category *</label>
        <select id="ic" value={form.category} onChange={e => setF('category', e.target.value)}>
          <option value="unequal participation">Unequal participation</option><option value="conflict">Conflict</option></select>
        <label htmlFor="id">Issue description *</label>
        <textarea id="id" value={form.description} onChange={e => setF('description', e.target.value)} />
        <label htmlFor="if">Follow-up date</label>
        <input id="if" type="date" value={form.follow_up} onChange={e => setF('follow_up', e.target.value)} />
        <button>Save issue</button>
      </form></section>

    {data.issues.length === 0 && <p>No issues recorded.</p>}
    {data.issues.map(i => (
      <section className="panel" key={i.id}>
        <h2>{code(i.id)} · {i.category} <small>· {i.status}</small></h2>
        <p>{i.group}{i.student ? ` · ${i.student}` : ''} · Owner: {i.owner || '–'} · Follow-up: {i.follow_up || '–'}</p>
        <p>{i.description}</p>
        <h3>Dated support and resolution notes</h3>
        {i.notes.map(n => <p key={n.id}><strong>{when(n.when)} · {n.author}</strong><br />{n.note}</p>)}
        <label htmlFor={'n' + i.id}>Staff note * (action taken, support offered or resolution)</label>
        <textarea id={'n' + i.id} value={notes[i.id] || ''} onChange={e => setNotes({ ...notes, [i.id]: e.target.value })} />
        <label htmlFor={'s' + i.id}>Status</label>
        <select id={'s' + i.id} value={status[i.id] || i.status} onChange={e => setStatus({ ...status, [i.id]: e.target.value })}>
          {['Open', 'In progress', 'Resolved'].map(s => <option key={s}>{s}</option>)}</select>
        <button className="sec" onClick={() => update(i)}>Add dated note</button>
        <p className="note">Issues are not resolved automatically. This tracks staff decisions and follow-up; it is not a chat.</p>
      </section>))}
  </>)
}

function Deadlines({ token }) {
  const [data, setData] = useState(null)
  const [msg, setMsg] = useState('')
  const [errors, setErrors] = useState([])
  const [f, setF] = useState({ form: '', until: '', reason: '' })
  const [picked, setPicked] = useState([])
  const load = async () => setData((await api('/staff/deadlines/', { token })).data)
  useEffect(() => { load() }, [])

  async function submit(e) {
    e.preventDefault()
    const r = await api('/staff/deadlines/extend/', { token, body: { ...f, users: picked } })
    if (r.ok) {
      setErrors([]); setMsg(`Deadline extended for ${r.data.count} student(s) and recorded.`)
      setF(x => ({ ...x, until: '', reason: '' })); setPicked([]); await load()
    } else { setMsg(''); setErrors(r.data.errors || ['Something went wrong.']) }
  }
  if (!data) return <p>Loading…</p>
  const chosen = data.forms.find(x => String(x.id) === String(f.form))
  const eligible = chosen ? chosen.students.filter(s => s.status !== 'Submitted') : []
  const allPicked = eligible.length > 0 && eligible.every(s => picked.includes(s.id))
  const toggle = id => setPicked(p => p.includes(id) ? p.filter(x => x !== id) : [...p, id])
  return (<>
    <Messages msg={msg} errors={errors} />
    <section className="panel"><h2>Extend a deadline</h2>
      <form onSubmit={submit}>
        <label htmlFor="df">Questionnaire / review *</label>
        <select id="df" value={f.form} onChange={e => { setF({ ...f, form: e.target.value }); setPicked([]) }}>
          <option value="">Choose…</option>{data.forms.map(x => <option key={x.id} value={x.id}>{x.title}</option>)}</select>
        <fieldset><legend>Students * ({picked.length} selected)</legend>
          {!chosen && <p>Choose a questionnaire or review first.</p>}
          {chosen && eligible.length === 0 && <p>Everyone has submitted, so there is nobody to extend.</p>}
          {eligible.length > 0 && <>
            <button type="button" className="sec" onClick={() => setPicked(allPicked ? [] : eligible.map(s => s.id))}>{allPicked ? 'Clear selection' : 'Select all'}</button>
            {eligible.map(s => (
              <label key={s.id} className="inline"><input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />{s.name} · {s.status}</label>))}</>}
        </fieldset>
        <label htmlFor="dd">New deadline (17:00 on this date) *</label>
        <input id="dd" type="date" min={new Date().toISOString().slice(0, 10)} value={f.until} onChange={e => setF({ ...f, until: e.target.value })} />
        <label htmlFor="dr">Reason * (recorded for each student)</label>
        <input id="dr" value={f.reason} onChange={e => setF({ ...f, reason: e.target.value })} />
        <button>Extend deadline</button>
      </form></section>
    {data.forms.map(x => (
      <section className="panel" key={x.id}><h2>{x.title}</h2>
        <p>Standard deadline: {when(x.deadline)}</p>
        <table><thead><tr><th>Student</th><th>Status</th><th>Due</th></tr></thead>
          <tbody>{x.students.map(s => <tr key={s.id}><td>{s.name}</td><td>{s.status}</td><td>{when(s.due)}{s.extended ? ' · Extended' : ''}</td></tr>)}</tbody></table>
      </section>))}
  </>)
}

function FormationResponses({ token }) {
  const [d, setD] = useState(null)
  useEffect(() => { api('/staff/formation/', { token }).then(r => setD(r.data)) }, [])
  if (!d) return <p>Loading…</p>
  if (!d.title) return <p>No formation questionnaire has been set up yet.</p>
  const done = d.rows.filter(r => r.status === 'Submitted').length
  return (
    <section className="panel"><h2>{d.title}</h2>
      <p>{done} of {d.rows.length} students have submitted. Use these responses to balance groups manually. Only staff can see them.</p>
      <div className="tw"><table>
        <thead><tr><th>Student</th><th>Group</th><th>Status</th><th>Skills</th><th>Availability</th><th>Response</th></tr></thead>
        <tbody>{d.rows.map(r => (
          <tr key={r.id}><td>{r.name}</td><td>{r.group || 'No group'}</td><td>{r.status}</td>
            <td>{r.skills || '–'}</td><td>{r.availability || '–'}</td><td>{r.comment || '–'}</td></tr>))}</tbody>
      </table></div></section>)
}

function FormBuilder({ token }) {
  const [forms, setForms] = useState(null)
  const [edit, setEdit] = useState({})
  const [msg, setMsg] = useState('')
  const [errors, setErrors] = useState([])
  const lines = a => (a || []).join('\n')
  const load = async () => {
    const list = (await api('/staff/forms/', { token })).data.forms
    setForms(list)
    setEdit(Object.fromEntries(list.map(f => [f.id, { title: f.title, deadline: f.deadline_date,
      config: { ...f.config, skills: lines(f.config.skills), availability: lines(f.config.availability) } }])))
  }
  useEffect(() => { load() }, [])
  const setE = (id, k, v) => setEdit(p => ({ ...p, [id]: { ...p[id], [k]: v } }))
  const setC = (id, k, v) => setEdit(p => ({ ...p, [id]: { ...p[id], config: { ...p[id].config, [k]: v } } }))

  async function save(f) {
    const e = edit[f.id]
    const split = t => String(t || '').split('\n').map(x => x.trim()).filter(Boolean)
    const config = { ...e.config }
    if (f.kind === 'formation') { config.skills = split(config.skills); config.availability = split(config.availability) }
    const r = await api(`/staff/forms/${f.id}/update/`, { token, body: { title: e.title, deadline: e.deadline, config } })
    if (r.ok) { setErrors([]); setMsg('Saved.'); await load() }
    else { setMsg(''); setErrors(r.data.errors || ['Something went wrong.']) }
  }
  if (!forms) return <p>Loading…</p>
  return (<>
    <Messages msg={msg} errors={errors} />
    {forms.map(f => {
      const e = edit[f.id]
      if (!e) return null
      const fields = f.kind === 'formation'
        ? [['q1', 'Question 1 prompt (multiple choice)'], ['skills', 'Skill options (one per line)', true], ['q2', 'Question 2 prompt (single choice)'],
           ['availability', 'Availability options (one per line)', true], ['q3', 'Question 3 prompt (short text)']]
        : [['q1', 'Question 1 prompt (rating 1 to 5)'], ['q2', 'Question 2 prompt (rating 1 to 5)'], ['q3', 'Question 3 prompt (private comment)']]
      return (
        <section className="panel" key={f.id}><h2>{f.title} <small>· {f.kind === 'formation' ? 'Formation questionnaire' : 'Peer review'}</small></h2>
          {f.locked && <p className="info">{f.responses} student(s) have already submitted. You can edit the wording and add options, but options students have already answered cannot be removed.</p>}
          <label htmlFor={`t${f.id}`}>Title *</label>
          <input id={`t${f.id}`} value={e.title} onChange={x => setE(f.id, 'title', x.target.value)} />
          <label htmlFor={`d${f.id}`}>Deadline (17:00 on this date) *</label>
          <input id={`d${f.id}`} type="date" min={new Date().toISOString().slice(0, 10)} value={e.deadline} onChange={x => setE(f.id, 'deadline', x.target.value)} />
          {fields.map(([key, label, area]) => (
            <div key={key}>
              <label htmlFor={`${key}${f.id}`}>{label} *</label>
              {area
                ? <textarea id={`${key}${f.id}`} value={e.config[key]} onChange={x => setC(f.id, key, x.target.value)} />
                : <input id={`${key}${f.id}`} value={e.config[key]} onChange={x => setC(f.id, key, x.target.value)} />}
            </div>))}
          <button onClick={() => save(f)}>Save changes</button>
        </section>)
    })}
  </>)
}

function Suggest({ token, onDone }) {
  const [size, setSize] = useState(4)
  const [strategy, setStrategy] = useState('skills')
  const [plan, setPlan] = useState(null)
  const [names, setNames] = useState([])
  const [msg, setMsg] = useState('')
  const [errors, setErrors] = useState([])

  async function suggest(e) {
    e.preventDefault()
    const r = await api('/staff/groups/suggest/', { token, body: { size, strategy } })
    if (!r.ok) { setPlan(null); setMsg(''); return setErrors(r.data.errors || ['Something went wrong.']) }
    setErrors([]); setMsg(''); setPlan(r.data)
    setNames(r.data.groups.map((_, i) => 'Group ' + (i + 1)))
  }
  async function createAll() {
    const r = await api('/staff/groups/create-suggested/', { token, body: {
      semester: '2026/27 S1', groups: plan.groups.map((g, i) => ({ name: names[i], members: g.members.map(m => m.id) }))
    } })
    if (r.ok) { setErrors([]); setMsg(`${r.data.count} group(s) created together.`); setPlan(null); onDone() }
    else setErrors(r.data.errors || ['Something went wrong.'])
  }
  return (
    <section className="panel"><h2>Suggest groups</h2>
      <p>Generate a proposed allocation from eligible ungrouped students. Review and rename every group before confirming; nothing is created until you confirm.</p>
      <Messages msg={msg} errors={errors} />
      <form onSubmit={suggest}>
        <label htmlFor="sg">Group size (2 to 8) *</label>
        <input id="sg" type="number" min="2" max="8" value={size} onChange={e => setSize(e.target.value)} />
        <label htmlFor="group-strategy">Assignment method</label>
        <select id="group-strategy" value={strategy} onChange={e => setStrategy(e.target.value)}>
          <option value="skills">Balance questionnaire skills</option><option value="alphabetical">Alphabetical by surname</option><option value="random">Random assignment</option>
        </select>
        <button>Suggest groups</button>
      </form>
      {plan && <>
        {plan.not_included.length > 0 && <p className="note">Not included (no questionnaire yet): {plan.not_included.join(', ')}</p>}
        {plan.groups.map((g, i) => (
          <div className="panel" key={i}>
            <label htmlFor={`sn${i}`}>Group name</label>
            <input id={`sn${i}`} value={names[i] || ''} onChange={e => setNames(n => n.map((x, j) => j === i ? e.target.value : x))} />
            {g.members.map(m => <p key={m.id}><strong>{m.name}</strong> · {m.skills}</p>)}
            <p className="note">Skills covered: {g.skills.join(', ') || '–'}</p>
          </div>))}
        <button type="button" onClick={createAll}>Create these groups</button></>}
    </section>)
}

function Statistics({ token }) {
  const [d, setD] = useState(null)
  useEffect(() => { api('/staff/stats/', { token }).then(r => setD(r.data)) }, [])
  if (!d) return <p>Loading…</p>
  function download() {
    const head = ['Group', 'Members', 'Average peer rating', 'Reviews done', 'Reviews expected', 'Open issues', 'Membership changes']
    const rows = d.groups.map(g => [g.group, g.members, g.avg_rating ?? '', g.reviews_done, g.reviews_expected, g.open_issues, g.membership_changes])
    const csv = [head, ...rows].map(r => r.map(c => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
    a.download = 'group-kpis.csv'
    a.click()
  }
  const t = d.totals
  return (<>
    <section className="panel"><h2>Cohort summary</h2>
      <p>{t.students} students · {t.grouped} in groups · {t.ungrouped} not yet in a group</p>
      <p>{t.formation_submitted} questionnaires submitted · {t.open_issues} open issues</p></section>
    <section className="panel"><h2>Group statistics</h2>
      <div className="tw"><table>
        <thead><tr><th>Group</th><th>Members</th><th>Avg peer rating</th><th>Reviews done</th><th>Open issues</th><th>Membership changes</th></tr></thead>
        <tbody>{d.groups.map(g => (
          <tr key={g.group}><td>{g.group}</td><td>{g.members}</td><td>{g.avg_rating == null ? '–' : g.avg_rating + ' / 5'}</td>
            <td>{g.reviews_done} of {g.reviews_expected}</td><td>{g.open_issues}</td><td>{g.membership_changes}</td></tr>))}</tbody>
      </table></div>
      <p className="note">Averages are evidence for staff decisions, not an automatic group score.</p>
      <button onClick={download}>Export KPIs (CSV)</button></section>
  </>)
}

function Flags({ token, onRecord }) {
  const [flags, setFlags] = useState(null)
  useEffect(() => { api('/staff/flags/', { token }).then(r => setFlags(r.data.flags)) }, [])
  if (!flags) return null
  return (
    <section className="panel"><h2>Flagged for review ({flags.length})</h2>
      {flags.length === 0 && <p>No flags.</p>}
      {flags.map((f, n) => (
        <div className="row" key={n}>
          <span><strong>{f.group} · {f.type}</strong>{f.student ? ` · ${f.student}` : ''}<br />{f.detail}</span>
          {f.recordable && <button className="sec" onClick={() => onRecord(f)}>Record issue</button>}
        </div>))}
      <p className="note">Flags are evidence for staff decisions, not automatic conclusions.</p></section>)
}

function Staff({ d, token }) {
  const [tab, setTab] = useState('Overview')
  const [prefill, setPrefill] = useState(null)
  const record = f => {
    setPrefill({ group: String(f.group_id), student: f.student_id ? String(f.student_id) : '', category: f.category,
      description: `${f.type}: ${f.student ? f.student + ' · ' : ''}${f.detail}` })
    setTab('Issues')
  }
  return (<>
    <div className="tabs" role="tablist">
        {['Overview', 'Groups', 'Formation responses', 'Review results', 'Statistics', 'Issues', 'Deadlines', 'Form builder'].map(t => <button type="button" role="tab" aria-selected={tab === t} key={t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{t}</button>)}
    </div>
    {tab === 'Overview' ? <Overview d={d} token={token} onRecord={record} />
      : tab === 'Groups' ? <Groups token={token} />
      : tab === 'Review results' ? <Reviews token={token} />
      : tab === 'Statistics' ? <Statistics token={token} />
      : tab === 'Issues' ? <Issues token={token} prefill={prefill} />
      : tab === 'Deadlines' ? <Deadlines token={token} />
      : tab === 'Form builder' ? <FormBuilder token={token} />
      : <FormationResponses token={token} />}
  </>)
}

const fmt = q => (q == null ? 'Not observed' : q + ' / 5')
const when = d => new Date(d).toLocaleDateString('en-GB')

function Messages({ msg, errors }) {
  return (<>
    {msg && <p className="ok" role="status">{msg}</p>}
    {errors.length > 0 && <div className="err" role="alert"><ul>{errors.map(e => <li key={e}>{e}</li>)}</ul></div>}
  </>)
}

function Formation({ token }) {
  const [info, setInfo] = useState(null)
  const [skills, setSkills] = useState([])
  const [avail, setAvail] = useState('')
  const [comment, setComment] = useState('')
  const [errors, setErrors] = useState([])
  const [msg, setMsg] = useState('')
  const load = async () => setInfo((await api('/student/forms/', { token })).data)
  useEffect(() => { load() }, [])

  async function submit(e) {
    e.preventDefault()
    const r = await api('/student/formation/', { token, body: { skills, availability: avail, comment } })
    if (r.ok) { setErrors([]); setMsg('Questionnaire submitted. Thank you.'); load() }
    else { setMsg(''); setErrors(r.data.errors || ['Something went wrong.']) }
  }
  if (!info) return <p>Loading…</p>
  const f = info.formation
  if (!f) return <p>No questionnaire is available.</p>
  return (<>
    <section className="panel"><h2>{f.title}</h2>
      <p>Deadline: {when(f.deadline)}{f.extended ? ' (extended)' : ''} · Status: {f.submitted ? 'Submitted' : f.overdue ? 'Overdue' : 'Pending'}</p>
      <p>Your responses help staff understand skills and availability. Staff create and balance groups manually.</p></section>
    <Messages msg={msg} errors={errors} />
    {!f.submitted && (
      <form className="panel" onSubmit={submit}>
        <fieldset><legend>Question 1 · {f.config.q1} *</legend>
          {f.config.skills.map(s => (
            <label key={s} className="inline"><input type="checkbox" checked={skills.includes(s)}
              onChange={() => setSkills(p => p.includes(s) ? p.filter(x => x !== s) : [...p, s])} />{s}</label>))}
        </fieldset>
        <fieldset><legend>Question 2 · {f.config.q2} *</legend>
          {f.config.availability.map(a => (
            <label key={a} className="inline"><input type="radio" name="avail" checked={avail === a} onChange={() => setAvail(a)} />{a}</label>))}
        </fieldset>
        <label htmlFor="fc">Question 3 · {f.config.q3} * (up to 500 characters)</label>
        <textarea id="fc" maxLength={500} value={comment} onChange={e => setComment(e.target.value)} />
        <button>Submit questionnaire</button>
      </form>)}
  </>)
}

function Rating({ label, name, value, onChange }) {
  return (
    <fieldset><legend>{label} (1 = lowest, 5 = highest) *</legend>
      {[1, 2, 3, 4, 5, 'na'].map(n => (
        <label key={n} className="inline"><input type="radio" name={name} checked={value === n} onChange={() => onChange(n)} />{n === 'na' ? 'Not observed' : n}</label>))}
    </fieldset>)
}

function PeerReview({ token }) {
  const [info, setInfo] = useState(null)
  const [vals, setVals] = useState({})
  const [errors, setErrors] = useState([])
  const [msg, setMsg] = useState('')
  const load = async () => setInfo((await api('/student/forms/', { token })).data)
  useEffect(() => { load() }, [])
  const set = (id, k, v) => setVals(p => ({ ...p, [id]: { ...(p[id] || {}), [k]: v } }))

  async function submit(e) {
    e.preventDefault()
    const reviews = info.teammates.map(t => ({ reviewee: t.id, ...(vals[t.id] || {}) }))
    const r = await api('/student/peer-review/', { token, body: { reviews } })
    if (r.ok) { setErrors([]); setMsg('Peer review submitted. It is private to staff and cannot be edited.'); load() }
    else { setMsg(''); setErrors(r.data.errors || ['Something went wrong.']) }
  }
  if (!info) return <p>Loading…</p>
  const f = info.review
  if (!f || !info.group) return <p>No peer review is available for you yet.</p>
  return (<>
    <section className="panel"><h2>{f.title}</h2>
      <p>Group: {info.group} · Deadline: {when(f.deadline)}{f.extended ? ' (extended)' : ''} · Status: {f.submitted ? 'Submitted' : f.overdue ? 'Overdue' : 'Pending'}</p>
      <p>Only authorised staff can read your ratings and comments. You cannot edit a review after submitting, and you cannot see anyone else's.</p></section>
    <Messages msg={msg} errors={errors} />
    {!f.submitted && (
      <form onSubmit={submit}>
        {info.teammates.map(t => (
          <section className="panel" key={t.id}><h2>Review: {t.name}</h2>
            <Rating label={`Question 1 · ${f.config.q1}`} name={`q1-${t.id}`} value={(vals[t.id] || {}).q1} onChange={v => set(t.id, 'q1', v)} />
            <Rating label={`Question 2 · ${f.config.q2}`} name={`q2-${t.id}`} value={(vals[t.id] || {}).q2} onChange={v => set(t.id, 'q2', v)} />
            <label htmlFor={`c${t.id}`}>Question 3 · {f.config.q3} * (up to 1,000 characters)</label>
            <textarea id={`c${t.id}`} maxLength={1000} value={(vals[t.id] || {}).comment || ''} onChange={e => set(t.id, 'comment', e.target.value)} />
          </section>))}
        <button>Submit activity review</button>
      </form>)}
  </>)
}

function Reviews({ token }) {
  const [d, setD] = useState(null)
  useEffect(() => { api('/staff/reviews/', { token }).then(r => setD(r.data)) }, [])
  if (!d) return <p>Loading…</p>
  if (!d.title) return <p>No peer review has been set up yet.</p>
  return (<>
    <section className="panel"><h2>Completion tracker · {d.title}</h2>
      <table><thead><tr><th>Student</th><th>Group</th><th>Status</th><th>Due</th></tr></thead>
        <tbody>{d.tracker.map(t => <tr key={t.student}><td>{t.student}</td><td>{t.group}</td><td>{t.status}</td><td>{when(t.due)}{t.extended ? ' · Extended' : ''}</td></tr>)}</tbody></table></section>
    <section className="panel"><h2>Submitted reviews (read only)</h2>
      {d.reviews.length === 0 && <p>No reviews submitted yet.</p>}
      {d.reviews.map(r => (
        <p key={r.id}><strong>{r.reviewer} → {r.about}</strong> · {when(r.when)}<br />
          Q1: {fmt(r.q1)} · Q2: {fmt(r.q2)}<br />{r.comment}</p>))}</section>
  </>)
}

function MyGroup({ d }) {
  if (!d.group) return <p>You have not been placed in a group yet.</p>
  return (<>
    <section className="panel"><h2>Your group · {d.group}</h2>
      {d.members.map(m => <p key={m.name}><strong>{m.name}</strong><br />{m.role}</p>)}</section>
    <section className="panel"><h2>Your required tasks</h2>
      {d.tasks.map(t => <p key={t.title}><strong>{t.title}</strong><br />{t.status}</p>)}</section>
  </>)
}

function Student({ d, token }) {
  const [tab, setTab] = useState('My group')
  return (<>
    <div className="tabs" role="tablist">
      {['My group', 'Formation form', 'Peer review'].map(t => <button type="button" role="tab" aria-selected={tab === t} key={t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{t}</button>)}
    </div>
    {tab === 'My group' ? <MyGroup d={d} /> : tab === 'Formation form' ? <Formation token={token} /> : <PeerReview token={token} />}
  </>)
}

export default function App() {
  const [user, setUser] = useState(null)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [theme, setTheme] = useState(() => localStorage.getItem('continuity-theme') || 'light')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('continuity-theme', theme)
  }, [theme])

  async function login(e) {
    e.preventDefault()
    const r = await api('/auth/login/', { body: { email, password } })
    if (!r.ok) return setError(r.data.error)
    setError(''); setUser(r.data)
    const home = await api(r.data.role === 'staff' ? '/staff/overview/' : '/student/home/', { token: r.data.token })
    setData(home.data)
  }

  if (!user) return (
    <main><div className="topbar"><h1>Continuity</h1><button type="button" className="sec" aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? 'Dark' : 'Light'} theme</button></div><h2>Log in</h2>
      <form onSubmit={login}>
        <label htmlFor="email">Email address *</label>
        <input id="email" type="email" value={email} onChange={e => setEmail(e.target.value)} required />
        <label htmlFor="pw">Password *</label>
        <input id="pw" type="password" value={password} onChange={e => setPassword(e.target.value)} required />
        {error && <p className="err" role="alert">{error}</p>}
        <button>Log in</button>
      </form></main>)

  return (
    <main><div className="topbar"><h1>{user.role === 'staff' ? 'Semester overview' : 'My group'}</h1><button type="button" className="sec" aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? 'Dark' : 'Light'} theme</button></div>
      <p>Signed in as {user.name} ({user.role}) <button onClick={() => { setUser(null); setData(null) }}>Log out</button></p>
      {data && (user.role === 'staff' ? <Staff d={data} token={user.token} /> : <Student d={data} token={user.token} />)}</main>)
}
