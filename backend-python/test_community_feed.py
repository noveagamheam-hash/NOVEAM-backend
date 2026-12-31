"""Canonical Company posts in Community feed: no copied post records or split reactions."""
import ast
import copy
from contextlib import contextmanager
from pathlib import Path
import unittest
from community_feed import merge_community_posts, page_post_for_community

SOURCE=ast.parse((Path(__file__).parent/'main.py').read_text(encoding='utf-8'))


def function(name,scope):
    node=copy.deepcopy(next(n for n in SOURCE.body if isinstance(n,ast.FunctionDef) and n.name==name))
    node.decorator_list=[];node.args.defaults=[];node.returns=None
    for arg in node.args.args:arg.annotation=None
    exec(compile(ast.Module(body=[node],type_ignores=[]),'community_route','exec'),scope)
    return scope[name]


class HttpError(Exception):
    def __init__(self,code,detail):self.status_code=code;super().__init__(detail)


class Result:
    def __init__(self,rows):self.rows=rows
    def fetchall(self):return self.rows
    def fetchone(self):return self.rows[0] if self.rows else None


class CommunityTests(unittest.TestCase):
    def scope(self):
        self.personal=[{'id':1,'author_name':'Personal account','created_at':'2026-12-30T10:00:00Z','visibility':'PUBLIC'}]
        self.company=[{'id':1,'page_id':9,'author_user_id':7,'text':'Company announcement','created_at':'2026-12-31T10:00:00Z','media_file_id':20}]
        self.calls=[];self.rank_calls=[]
        class Connection:
            def execute(inner,sql,args):
                self.calls.append((sql,args))
                if 'uploaded_files' in sql:return Result([{'original_name':'announcement.png','content_type':'image/png','size_bytes':42}])
                if sql.startswith('SELECT * FROM page_posts WHERE id='):
                    return Result([p for p in self.company if p['id']==args[0]])
                return Result(self.company)
        @contextmanager
        def db():yield Connection()
        def rank(mode,authorization):
            self.rank_calls.append((mode,authorization));return {'posts':self.personal}
        scope=dict(db=db,current_user=lambda auth:({'id':7},None),HTTPException=HttpError,list_ranked_posts=rank,
                   serialize_page_post=lambda row,viewer:{**row,'page_name':'Noveam Company','page_type':'Company','page_photo_file_id':30,'can_manage':True,'like_count':4,'comment_count':2,'liked_by_me':False})
        function('serialize_community_page_post',scope)
        return scope

    def test_company_and_personal_posts_with_same_id_do_not_collide(self):
        scope=self.scope();result=function('community_feed',scope)('personalized','synthetic')['posts']
        self.assertEqual({p['feed_key'] for p in result},{'user:1','page:1'})
        page=next(p for p in result if p['source_type']=='page')
        self.assertEqual(page['author_name'],'Noveam Company')
        self.assertEqual(page['author_photo'],'file:30')
        self.assertEqual(page['author_profile_url'],'/page-profile.html?id=9')
        self.assertEqual(page['attachment']['content_type'],'image/png')
        self.assertEqual((page['like_count'],page['comment_count']),(4,2))
        self.assertEqual(self.rank_calls,[('personalized','synthetic')])
        self.assertTrue(all('INSERT' not in sql and 'UPDATE' not in sql for sql,_ in self.calls))

    def test_existing_page_posts_edits_and_deletions_project_without_backfill(self):
        scope=self.scope();feed=function('community_feed',scope)
        self.assertEqual(next(p for p in feed('personalized','synthetic')['posts'] if p['source_type']=='page')['text'],'Company announcement')
        self.company[0]['text']='Updated company announcement'
        result=feed('personalized','synthetic')['posts']
        self.assertEqual(next(p for p in result if p['source_type']=='page')['text'],'Updated company announcement')
        self.assertEqual(sum(p['feed_key']=='page:1' for p in result),1)
        self.company.clear()
        self.assertEqual([p['source_type'] for p in feed('personalized','synthetic')['posts']],['user'])

    def test_company_only_query_and_following_uses_page_follow_relationship(self):
        scope=self.scope();function('community_feed',scope)('following','synthetic')
        sql,args=next((sql,args) for sql,args in self.calls if 'JOIN organization_pages' in sql)
        self.assertIn("p.page_type IN ('Company','Startup')",sql)
        self.assertIn('organization_page_followers',sql)
        self.assertIn('f.page_id=pp.page_id AND f.user_id=%s',sql)
        self.assertEqual(args,[7])
        self.assertEqual(self.rank_calls,[('following','synthetic')])

    def test_company_posts_appear_even_without_personal_posts(self):
        scope=self.scope();self.personal.clear()
        self.assertEqual(function('community_feed',scope)('personalized','synthetic')['posts'][0]['feed_key'],'page:1')

    def test_invalid_mode_and_missing_page_post_fail_explicitly(self):
        scope=self.scope()
        with self.assertRaises(HttpError) as error:function('community_feed',scope)('invalid','synthetic')
        self.assertEqual(error.exception.status_code,400)
        with self.assertRaises(HttpError) as error:function('get_community_page_post',scope)(404,'synthetic')
        self.assertEqual(error.exception.status_code,404)
        result=function('get_community_page_post',scope)(1,'synthetic')
        self.assertEqual(result['source_type'],'page')
        self.assertEqual(result['text'],'Company announcement')

    def test_chronological_order_and_preserved_personal_ranking(self):
        users=[{'id':i,'created_at':'2026-12-30T10:00:00Z'} for i in [5,2,8,1]]
        company=[page_post_for_community({'id':1,'page_id':9,'page_name':'Company','page_type':'Company','created_at':'2026-12-31T10:00:00Z'})]
        result=merge_community_posts(users,company,'personalized')
        self.assertEqual([p['id'] for p in result if p['source_type']=='user'],[5,2,8,1])
        self.assertEqual(merge_community_posts(users,company,'chronological')[0]['feed_key'],'page:1')
        self.assertEqual(len(merge_community_posts(users+users,company+company,'personalized')),5)


if __name__=='__main__':unittest.main()
