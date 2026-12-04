"""Safe Atlas smoke test for the MongoDB persistence bridge and GridFS.
Run after setting MONGODB_URI and installing requirements. Uses and removes
one uniquely named temporary settings row and one temporary GridFS object.
"""
import os, uuid
import mongo_sqlite_bridge as bridge

if not os.environ.get('MONGODB_URI'):
    raise SystemExit('Set MONGODB_URI in your environment first; do not put it in this file.')

key = '_conversion_smoke_' + uuid.uuid4().hex
conn = None
media_key = None
try:
    print('MongoDB ping:', bridge.database().name)
    conn = bridge.connect()
    conn.execute('INSERT INTO settings(k,v) VALUES(?,?)', (key, 'first'))
    conn.commit()
    assert bridge.database()['settings'].find_one({'_id': key})['v'] == 'first'
    conn.execute('UPDATE settings SET v=? WHERE k=?', ('updated', key))
    conn.commit()
    assert bridge.database()['settings'].find_one({'_id': key})['v'] == 'updated'
    conn.execute('DELETE FROM settings WHERE k=?', (key,))
    conn.commit()
    assert bridge.database()['settings'].find_one({'_id': key}) is None

    from io import BytesIO
    media_key = bridge.upload_media(BytesIO(b'mongodb-gridfs-smoke-test'), 'conversion-test.txt', 'text/plain')
    stored = bridge.read_media(media_key[6:])
    assert stored.read() == b'mongodb-gridfs-smoke-test'
    bridge.delete_media(media_key[6:])
    media_key = None
    print('PASS: Atlas connection, SQL insert/update/delete sync, and GridFS upload/read/delete.')
finally:
    if conn is not None:
        try:
            conn.execute('DELETE FROM settings WHERE k=?', (key,))
            conn.commit()
            conn.close()
        except Exception:
            pass
    if media_key:
        bridge.delete_media(media_key[6:])
