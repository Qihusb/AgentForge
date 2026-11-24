'''
会话持久化SQLite存储层代码
'''


import json
from backend.core.rag.projects import connect

# 初始化
def init(db):
    db.execute('CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, data TEXT NOT NULL, updated INTEGER NOT NULL)')

# 读取全部会话
def all_chats():
    with connect() as db:
        init(db)
        return [json.loads(row['data']) for row in db.execute('SELECT data FROM conversations ORDER BY updated DESC')]

# 插入/更新会话
def upsert(chat, overwrite=True):
    with connect() as db:
        init(db)
        statement = 'INSERT OR REPLACE' if overwrite else 'INSERT OR IGNORE'
        db.execute(f'{statement} INTO conversations (id,data,updated) VALUES (?,?,?)', (chat['id'], json.dumps(chat, ensure_ascii=False), chat.get('updated', 0)))

# 根据id删除单条会话
def delete(chat_id):
    with connect() as db:
        init(db)
        return db.execute('DELETE FROM conversations WHERE id=?', (chat_id,)).rowcount

# 批量导入本地会话列表
def import_local(chats):
    import hashlib
    with connect() as db:
        init(db)
        for original in chats:
            chat = dict(original)
            row = db.execute('SELECT data FROM conversations WHERE id=?', (chat['id'],)).fetchone()
            if row is not None:
                if json.loads(row['data']) == chat:
                    continue
                # Preserve a divergent browser copy rather than overwrite either version.
                encoded = json.dumps(chat, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
                suffix = hashlib.sha256(encoded.encode('utf-8')).hexdigest()[:16]
                chat['id'] = chat['id'] + '-recovered-' + suffix
                chat['title'] = str(chat.get('title', '会话')) + '（本地备份）'
            db.execute('INSERT OR IGNORE INTO conversations (id,data,updated) VALUES (?,?,?)', (chat['id'], json.dumps(chat, ensure_ascii=False), chat.get('updated', 0)))
    return all_chats()
