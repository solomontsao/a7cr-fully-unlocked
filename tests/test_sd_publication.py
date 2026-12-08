"""Regression for drafts excluded by the tag endpoint and immutable assets."""
import copy
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import publish_firmware_247 as publish

def test_finds_draft_through_release_inventory(monkeypatch):
    draft={'id':17,'tag_name':'firmware-v2.48','draft':True}
    def api(path,*args):
        assert '/releases?' in path and not '/releases/tags/' in path
        return [draft]
    monkeypatch.setattr(publish,'api',api)
    assert publish.find_release('firmware-v2.48') is draft
    assert publish.find_release('absent') is None

def test_publish_only_after_complete_asset_verification(monkeypatch):
    draft={'id':17,'tag_name':'firmware-v2.48','draft':True,'assets':[{'name':'DAT','size':10,'digest':'sha256:abc','state':'uploaded'}]}
    expected={'DAT':(10,'sha256:abc','uploaded')};calls=[]
    def api(path,*args):
        calls.append((path,args));assert path.endswith('/releases/17')
        return {**draft,'draft':False,'prerelease':True}
    monkeypatch.setattr(publish,'api',api)
    assert publish.publish_draft(draft,expected)['draft'] is False
    assert len(calls)==2 and 'PATCH' in calls[0][1]
    calls.clear();bad=copy.deepcopy(draft);bad['assets'][0]['digest']='sha256:changed'
    with pytest.raises(AssertionError):publish.publish_draft(bad,expected)
    assert not calls

def test_duplicate_or_incomplete_assets_cannot_be_published(monkeypatch):
    row={'name':'DAT','size':10,'digest':'sha256:abc','state':'uploaded'}
    with pytest.raises(AssertionError):publish.asset_inventory({'assets':[row,row]})
    monkeypatch.setattr(publish,'api',lambda *args:pytest.fail('Mutation must not be attempted'))
    with pytest.raises(AssertionError):publish.publish_draft({'assets':[]},{'DAT':(10,'sha256:abc','uploaded')})
