"""Page image ownership, persistence, upload and access checks without live services."""
import ast
import copy
import io
import secrets
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from page_branding import page_branding_values

SOURCE = ast.parse((Path(__file__).parent / 'main.py').read_text(encoding='utf-8'))


class HttpError(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def function(name, scope):
    node = copy.deepcopy(next(n for n in SOURCE.body if isinstance(n, ast.FunctionDef) and n.name == name))
    node.decorator_list = []
    node.args.defaults = []
    node.returns = None
    for arg in node.args.args:
        arg.annotation = None
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'branding_route', 'exec'), scope)
    return scope[name]


class Result:
    def __init__(self, row):
        self.row = row
    def fetchone(self):
        return self.row


class BrandingTests(unittest.TestCase):
    def setUp(self):
        self.fastapi = patch.dict(sys.modules, {'fastapi': types.SimpleNamespace(HTTPException=HttpError)})
        self.fastapi.start()
        self.addCleanup(self.fastapi.stop)

    def test_new_images_must_belong_to_uploader_and_correct_slot(self):
        class Connection:
            def execute(self, sql, args):
                return Result({'id': args[0]} if args in [(4, 7, 'page_profile_photo'), (5, 7, 'page_cover_photo')] else None)
        conn = Connection()
        payload = types.SimpleNamespace(photo_file_id=4, cover_file_id=5, model_fields_set={'photo_file_id','cover_file_id'})
        self.assertEqual(page_branding_values(conn, payload, 7), (4, 5))
        for viewer, photo, cover in [(8, 4, 5), (7, 5, 4), (7, 99, 5)]:
            payload.photo_file_id, payload.cover_file_id = photo, cover
            with self.assertRaises(HttpError) as error:
                page_branding_values(conn, payload, viewer)
            self.assertEqual(error.exception.status_code, 400)

    def test_legacy_edits_preserve_images_and_explicit_null_removes(self):
        class NoLookup:
            def execute(self, *args):
                raise AssertionError('Retained images must not require original uploader ownership')
        existing = {'photo_file_id':4, 'cover_file_id':5}
        payload = types.SimpleNamespace(photo_file_id=None, cover_file_id=None, model_fields_set=set())
        self.assertEqual(page_branding_values(NoLookup(), payload, 8, existing), (4, 5))
        payload.model_fields_set = {'photo_file_id'}
        self.assertEqual(page_branding_values(NoLookup(), payload, 8, existing), (None, 5))
        payload.photo_file_id = 4
        self.assertEqual(page_branding_values(NoLookup(), payload, 8, existing), (4, 5))

    def test_media_is_private_until_attached_to_a_page(self):
        for owner, attached, category, expected in [(7,False,'page_profile_photo',True),(8,False,'page_profile_photo',False),(8,True,'page_cover_photo',True),(8,True,'medical_document',False)]:
            row = {'owner_user_id':owner,'category':category,'content_type':'image/png'}
            class Connection:
                def execute(inner, sql, args):
                    if 'uploaded_files' in sql: return Result(row)
                    if 'organization_pages' in sql: return Result({'id':1} if attached else None)
                    return Result(None)
            @contextmanager
            def db(): yield Connection()
            scope = dict(db=db,current_user=lambda auth:({'id':7},None),_table_exists=lambda *args:True,
                         HTTPException=HttpError,SOCIAL_POST_MEDIA_TYPES={'image/png'},stored_media_response=lambda r:'allowed',post_visible_to=lambda *args:False)
            read = function('authenticated_media',scope)
            if expected:self.assertEqual(read(4,'synthetic'),'allowed')
            else:
                with self.assertRaises(HttpError) as error:read(4,'synthetic')
                self.assertEqual(error.exception.status_code,403)

    def upload_scope(self, directory, fail_database=False):
        calls=[];cleanup=[];remote=[]
        class Connection:
            def execute(inner, sql, args):
                if fail_database:raise RuntimeError('Synthetic database failure')
                calls.append((sql,args));return Result({'id':12})
        @contextmanager
        def db():yield Connection()
        scope=dict(current_user=lambda auth:({'id':7},None),HTTPException=HttpError,
                   SOCIAL_IMAGE_TYPES={'image/png','image/jpeg','image/webp'},MAX_UPLOAD_BYTES=10*1024*1024,
                   ALLOWED_UPLOAD_TYPES={'image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp'},
                   secrets=secrets,Path=Path,datetime=datetime,timezone=timezone,db=db,
                   supabase_storage_client=None,_stored_path=lambda name:Path(directory)/name,
                   upload_to_supabase=lambda **kwargs:remote.append(kwargs),cleanup_failed_upload=lambda name:(cleanup.append(name),(Path(directory)/name).unlink(missing_ok=True)))
        function('_validate_upload',scope)
        return scope,calls,cleanup,remote

    def test_upload_validates_kind_type_size_and_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            scope,calls,_,_=self.upload_scope(directory)
            upload=function('upload_page_branding',scope)
            for kind,ctype,data,code in [('bad','image/png',b'x',400),('photo','image/svg+xml',b'<svg/>',415),('photo','image/png',b'',400),('cover','image/png',b'x'*(10*1024*1024+1),413),('photo','image/png',b'not-png',415)]:
                item=types.SimpleNamespace(content_type=ctype,filename='test.png',file=io.BytesIO(data))
                with self.assertRaises(HttpError) as error:upload(kind,item,'synthetic')
                self.assertEqual(error.exception.status_code,code)
            self.assertEqual(calls,[])
            self.assertEqual(list(Path(directory).iterdir()),[])

    def test_valid_upload_stores_category_and_cleans_up_failed_database_write(self):
        data=b'\x89PNG\r\n\x1a\nfixture'
        with tempfile.TemporaryDirectory() as directory:
            for kind,category in [('photo','page_profile_photo'),('cover','page_cover_photo')]:
                scope,calls,_,remote=self.upload_scope(directory)
                item=types.SimpleNamespace(content_type='image/png',filename='test.png',file=io.BytesIO(data))
                result=function('upload_page_branding',scope)(kind,item,'synthetic')
                self.assertEqual(result,{'id':12,'kind':kind})
                self.assertEqual(calls[0][1][0:2],(7,category))
                self.assertEqual((Path(directory)/calls[0][1][3]).read_bytes(),data)
                self.assertEqual(remote,[])
            scope,calls,cleanup,_=self.upload_scope(directory,True)
            item=types.SimpleNamespace(content_type='image/png',filename='test.png',file=io.BytesIO(data))
            with self.assertRaises(RuntimeError):function('upload_page_branding',scope)('photo',item,'synthetic')
            self.assertEqual(len(cleanup),1)
            self.assertFalse((Path(directory)/cleanup[0]).exists())

    def test_create_update_persist_both_images_for_every_page_type(self):
        for page_type in ['Company','Institute','Studio / Creator','Community / Association']:
            row = {'id':1,'owner_user_id':7,'photo_file_id':None,'cover_file_id':None}
            class Connection:
                def execute(inner, sql, args):
                    if 'uploaded_files' in sql:
                        return Result({'id':args[0]} if args in [(4,7,'page_profile_photo'),(5,7,'page_cover_photo')] else None)
                    if 'INSERT INTO organization_pages' in sql:
                        row.update(name=args[1],page_type=args[2],photo_file_id=args[9],cover_file_id=args[10])
                        return Result({'id':1})
                    if 'UPDATE organization_pages' in sql:
                        row.update(photo_file_id=args[8],cover_file_id=args[9])
                    return Result(dict(row))
            @contextmanager
            def db():yield Connection()
            scope=dict(db=db,current_user=lambda auth:({'id':7},None),page_branding_values=page_branding_values,
                       datetime=datetime,timezone=timezone,serialize_org_page=lambda row,viewer:dict(row),
                       audit=lambda *args:None,HTTPException=HttpError)
            payload=types.SimpleNamespace(name='Noveam',page_type=page_type,category='',location='',about='',website='',contact='',services='',photo_file_id=4,cover_file_id=5,model_fields_set={'photo_file_id','cover_file_id'})
            result=function('create_organization_page',scope)(payload,'synthetic')
            self.assertEqual((result['photo_file_id'],result['cover_file_id']),(4,5))
            # Old clients omit images: existing references must survive their save.
            payload.model_fields_set=set();payload.photo_file_id=None;payload.cover_file_id=None
            result=function('update_organization_page',scope)(1,payload,'synthetic')
            self.assertEqual((result['photo_file_id'],result['cover_file_id']),(4,5))
            payload.model_fields_set={'photo_file_id'}
            result=function('update_organization_page',scope)(1,payload,'synthetic')
            self.assertEqual((result['photo_file_id'],result['cover_file_id']),(None,5))

    def test_editor_can_retain_another_uploaders_images_but_member_cannot_edit(self):
        row={'id':1,'owner_user_id':8,'photo_file_id':4,'cover_file_id':5}
        class Connection:
            editor=True
            def execute(inner,sql,args):
                if 'SELECT * FROM organization_pages' in sql:return Result(row)
                if 'organization_page_members' in sql:return Result({'id':1} if inner.editor else None)
                if 'uploaded_files' in sql:raise AssertionError('Unchanged images require no ownership lookup')
                return Result(row)
        conn=Connection()
        @contextmanager
        def db():yield conn
        scope=dict(db=db,current_user=lambda auth:({'id':7},None),page_branding_values=page_branding_values,
                   datetime=datetime,timezone=timezone,serialize_org_page=lambda row,viewer:dict(row),HTTPException=HttpError)
        payload=types.SimpleNamespace(name='Noveam',page_type='Company',category='',location='',about='',website='',contact='',services='',photo_file_id=None,cover_file_id=None,model_fields_set=set())
        self.assertEqual(function('update_organization_page',scope)(1,payload,'synthetic')['cover_file_id'],5)
        conn.editor=False
        with self.assertRaises(HttpError) as error:function('update_organization_page',scope)(1,payload,'synthetic')
        self.assertEqual(error.exception.status_code,403)

    def test_feed_identity_serializes_the_page_photo(self):
        class Connection:
            def execute(inner,sql,args):
                if 'organization_pages' in sql:return Result({'id':1,'name':'Noveam','page_type':'Company','photo_file_id':4})
                if 'FROM users' in sql:return Result({'username':'publisher'})
                if 'COUNT(*)' in sql:return Result({'n':2})
                return Result(None)
        @contextmanager
        def db():yield Connection()
        scope=dict(db=db,_page_post_permission=lambda *args:({},'Owner',True))
        result=function('serialize_page_post',scope)({'id':10,'page_id':1,'author_user_id':7},7)
        self.assertEqual(result['page_photo_file_id'],4)
        self.assertEqual(result['page_name'],'Noveam')

    def test_configured_remote_storage_uses_existing_storage_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            scope,calls,_,remote=self.upload_scope(directory);scope['supabase_storage_client']=object()
            item=types.SimpleNamespace(content_type='image/png',filename='test.png',file=io.BytesIO(b'\x89PNG\r\n\x1a\nfixture'))
            function('upload_page_branding',scope)('photo',item,'synthetic')
            self.assertEqual(len(remote),1)
            self.assertEqual(list(Path(directory).iterdir()),[])


if __name__=='__main__':unittest.main()
