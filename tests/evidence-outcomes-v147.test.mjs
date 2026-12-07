import assert from 'node:assert/strict';
import test from 'node:test';
import {retainedIssuerSources} from '../app/lib/reviewAnswerView.ts';

const url = 'https://www.example.org/standard';
const quote = 'A complete review-only clause with exceptions.';
const receipt = {url,title:'Test issuer',text:quote,used_for_nli:false,verified_publisher_clause:true};
const originals=[{text:quote,source_url:url}];
const load=(r=receipt,e=originals,status='needs_review',outcome='issuer_original_review')=>
  retainedIssuerSources(status,outcome,[{foreign_official_candidates:[r,r]}],e);

test('show a deduplicated review-only clause iff it is the retained exact original',()=>{
  assert.deepEqual(load(),[{url,title:receipt.title,text:quote}]);
  assert.deepEqual(load({...receipt,text:quote+' Changed.'}),[]);
  assert.deepEqual(load({...receipt,verified_publisher_clause:false}),[]);
  assert.deepEqual(load({...receipt,used_for_nli:true}),[]);
  assert.deepEqual(load(receipt,originals,'completed'),[]);
  assert.deepEqual(load(receipt,originals,'needs_review','not_adopted'),[]);
});

test('do not link a non-HTTPS or credential-bearing source even if retained',()=>{
  for (const unsafe of ['http://www.example.org/standard','https://u:p@www.example.org/standard']) {
    assert.deepEqual(load({...receipt,url:unsafe},[{text:quote,source_url:unsafe}]),[]);
  }
});
