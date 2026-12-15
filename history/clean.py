"""Readable, redacted transcript of a Claude Code session: user and assistant text and tool calls, no tool output."""
import json,re,sys
KEEP={'noreply@anthropic.com'}
def scrub(t):
    t=re.sub(r'[\w.%+-]+@[\w.-]+\.[a-z]{2,}',lambda m:m[0] if m[0] in KEEP else '[email removed]',t,flags=re.I)
    t=re.sub(r'[A-Za-z]:[\\/]+[^"\'<>|\s`]*Resumes?[\\/]+[^"\'<>|\s`]*','[resume file]',t)
    t=re.sub(r'\(?\+?1?[ .-]?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}','[phone removed]',t)
    t=re.sub(r'rahul[ _]?singh[ _]?ghanghas','[name]',t,flags=re.I)
    t=re.sub(r'ghanghas\w*','[name]',t,flags=re.I)
    t=re.sub(r'anshu[ -]?website|rsg[ -]?nexus|anshu|nexus|udyam[\w-]*','[other project]',t,flags=re.I)
    t=re.sub(r'currently \d+(\.\d+)? years','currently [n] years',t)
    t=re.sub(r'[^.\n]*\b[Yy]our resume (shows|lists)[^.\n]*\.','[resume detail removed]',t)
    t=re.sub(r'<system-reminder>.*?</system-reminder>','',t,flags=re.S)
    t=re.sub(r'<ide_[a-z_]+>.*?</ide_[a-z_]+>','',t,flags=re.S)
    return t.strip()
out=[]
for l in open(sys.argv[1],encoding='utf8'):
    r=json.loads(l);k=r.get('type')
    if k not in('user','assistant') or r.get('isSidechain'):continue
    c=r['message']['content'];ts=r.get('timestamp','')[:16].replace('T',' ')
    blocks=[dict(type='text',text=c)] if isinstance(c,str) else c
    for b in blocks:
        if not isinstance(b,dict):continue
        if b.get('type')=='text':
            t=scrub(b['text'])
            if not t or t.startswith(('<local-command','<command-','<task-notification','Base directory for this skill')):continue
            if t.startswith('This session is being continued'):t='*(Context summary inserted here: earlier part of the session was compacted.)*'
            out.append(f"\n### {'User' if k=='user' else 'Claude'} · {ts} UTC\n\n{t}\n")
        elif b.get('type')=='tool_use' and k=='assistant':
            i=b.get('input',{});d=i.get('description') or i.get('file_path') or i.get('pattern') or i.get('url') or i.get('query') or ''
            cmd=i.get('command','')
            line=f"- *{b['name']}*: {scrub(str(d))}"
            if cmd and '/memory' not in cmd:line+=f"\n  `{scrub(cmd)[:300].replace(chr(10),' ').replace('`',chr(39))}`"
            out.append(line)
open(sys.argv[2],'w',encoding='utf8').write(f"# Session {sys.argv[3]}\n\nRedacted: personal email addresses, phone numbers, the resume file and its owner's name. Tool output and reasoning are left out.\n"+'\n'.join(out)+'\n')
