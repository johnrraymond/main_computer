import sys,json,pathlib,boto3
from botocore.config import Config
from botocore.exceptions import ClientError
mode,nonce=sys.argv[1:]; creds=json.loads(pathlib.Path('/data/credentials.json').read_text());
def client(secret): return boto3.client('s3',endpoint_url='http://garage:3900',region_name='garage',aws_access_key_id=creds['access'],aws_secret_access_key=secret,config=Config(signature_version='s3v4',s3={'addressing_style':'path'},retries={'max_attempts':0},connect_timeout=5,read_timeout=10))
s=client(creds['secret']); bucket='bcfixture'; key='fixture.txt'
if mode=='write_list':
 s.put_object(Bucket=bucket,Key=key,Body=nonce.encode()); assert [x['Key'] for x in s.list_objects_v2(Bucket=bucket)['Contents']]==[key]
elif mode=='independent_bytes': assert s.get_object(Bucket=bucket,Key=key)['Body'].read()==nonce.encode()
elif mode=='wrong_key_denied':
 try: client('0'*64).get_object(Bucket=bucket,Key=key)
 except ClientError as e: assert e.response['ResponseMetadata']['HTTPStatusCode'] in (401,403)
 else: raise AssertionError('GARAGE_INVALID_KEY_ACCEPTED')
 assert s.get_object(Bucket=bucket,Key=key)['Body'].read()==nonce.encode()
else: raise ValueError(mode)
print('BC01D_PASS')
