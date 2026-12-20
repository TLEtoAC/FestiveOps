import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';

const html = readFileSync(new URL('../demo/simulator.html',import.meta.url),'utf8');
const engine=html.split('<script id="engine">')[1].split('</script>')[0];
const {presets,preview,decide,advance}=vm.runInNewContext(engine+';({presets,preview,decide,advance})');
function scenario(index,mode='auto'){
  const [,users,delay,failure,outage]=presets[index];
  return {users,delay,failure,outage,capacity:1,mode};
}

test('surge scales once then verifies three adjacent healthy minutes',()=>{
  const s=preview(scenario(0));
  assert.equal(s.status,'Resolved');
  assert.equal(s.changes,1);
  assert.equal(s.history[3].replicas,1);
  assert.equal(s.history[4].replicas,2);
  assert.equal(s.events.find(e=>e.title==='Recovery verified').minute,7);
});
test('baseline, outage and injected failures have distinct outcomes',()=>{
  assert.equal(preview(scenario(4)).status,'Healthy');
  const s=preview(scenario(2));
  assert.equal(s.history[2].errors,100);
  assert.equal(s.history[2].latency,9);
  assert.equal(s.history[4].errors,0);
  assert.equal(s.status,'Resolved');
  assert.equal(preview(scenario(3)).status,'Escalated');
});
test('dry run and monitoring never mutate capacity',()=>{
  for(const mode of ['dry','monitor']){
    const s=preview(scenario(0,mode));
    assert.equal(s.changes,0);
    assert.equal(s.replicas,1);
    assert.equal(s.events.some(e=>e.title==='Proposal only'),mode==='dry');
  }
});
test('slow payment requires approval and rejection stops the run',()=>{
  const c=scenario(1);
  for(const yes of [true,false]){
    const s=preview(c);
    assert.equal(s.approval,true);
    advance(s,c);
    assert.equal(s.minute,3);
    decide(s,yes);
    for(let i=0;i<15;i++)advance(s,c);
    assert.equal(s.route,yes?'standby':'primary');
    assert.equal(s.status,yes?'Resolved':'Escalated');
  }
});
test('live fault interrupts verification and capacity stays bounded',()=>{
  const c=scenario(1),s=preview(c);
  decide(s,true);
  advance(s,c);advance(s,c);
  assert.equal(s.passes,2);
  advance(s,{...c,failure:6});
  assert.equal(s.passes,0);
  for(let users=2;users<=400;users++){
    const run=preview({...scenario(0),users});
    assert.ok(run.changes<=2&&run.replicas<=3);
    assert.ok(run.history.every(m=>m.failed<=m.attempts));
  }
});
