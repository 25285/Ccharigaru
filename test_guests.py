import os,tempfile,io,sys
os.environ['DOCKERBUDDY_DATA_DIR']=tempfile.mkdtemp()
import app
a,b=app.app.test_client(),app.app.test_client()
for c in a,b: assert c.get('/').status_code==200
url='/api/documents'
def upload(c,body=b'Docker images contain unique apricot layers.'):
 return c.post(url,data={'file':(io.BytesIO(body),'note.txt')})
r=upload(a)
assert r.status_code==201,r.json
id=r.json['document']['id']
assert b.get(url).json['documents']==[]
assert b.delete(url+'/'+id).status_code==404
for c in a,b:
 result=c.post('/api/chat',json={'question':'What do Docker images contain?'}).json
 assert ('apricot' in str(result))==(c==a),result
assert upload(b,b'x'*5242881).status_code==413
for i in range(4): assert upload(a).status_code==201
assert upload(a).status_code==409
assert upload(b).status_code==201
assert a.delete('/api/session').status_code==200
assert len(b.get(url).json['documents'])==1
with app.connect() as db: db.execute('update guests set seen=0')
app.cleanup()
with app.connect() as db: assert db.execute('select count(*) from chunks').fetchone()[0]==0
print('Guest tests passed')
assert upload(a,b'Docker images are read-only templates. A Docker container is a running instance of an image. To map a port, use docker run -p 8080:80 nginx.').status_code==201
for question,expected in [('How do Docker images work?', 'templates'),('What is the difference between an image and a container?', 'running'),('How do I map a port?', '8080')]:
    result=a.post('/api/chat',json={'question':question}).json
    assert expected in result['answer'], result
print('Sample questions passed')
