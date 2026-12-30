// Offline test. Install zigbee-herdsman-converters 26.139.0 and zigbee-herdsman 11.3.0.
import assert from 'node:assert/strict';
import * as zhc from 'zigbee-herdsman-converters';
import definition from './zy-m100-s1.mjs';
const writes = [], reads = [], reports = [];
class Endpoint {
    ID = 1;
    supportsInputCluster() { return true; }
    getInputClusters() { return [{name:'msOccupancySensing',ID:0x406},{name:'msIlluminanceMeasurement',ID:0x400}]; }
    async bind() {}
    async configureReporting(cluster, items) { for(const item of items) reports.push({cluster, ...item}); }
    async read(cluster, attrs) { reads.push([cluster, attrs]); return {}; }
    async write(cluster, attrs) { writes.push([cluster, attrs]); }
}
const endpoint = new Endpoint();
const device = {type:'Router', ieeeAddr:'0x0000000000000001', modelID:'ZY-M100-S1-ZRD',
    manufacturerName:'Radar-ZRD', endpoints:[endpoint], getEndpoint: () => endpoint};
endpoint.getDevice = () => device;
definition.externalConverterName = 'zy-m100-s1.mjs';
zhc.addExternalDefinition(definition);
const d = await zhc.findByDevice(device);
assert.equal(d.model, device.modelID);
const exp = typeof d.exposes === 'function' ? d.exposes(device, {}) : d.exposes;
const meta = {device, mapped:d};
const occ = 'msOccupancySensing';
const names = exp.map(e=>e.name);
assert(!names.includes('presence_state') && !names.includes('presence_sensitivity'));
assert.deepEqual(definition.zigbeeModel, [device.modelID]);
assert.equal(d.ota, true);
async function decode(cluster, data) {
    const out = {};
    for (const f of d.fromZigbee.filter(c=>c.cluster===cluster && c.type.includes('readResponse'))) {
        Object.assign(out, await f.convert(d, {device, endpoint, cluster, type:'readResponse', data}, ()=>{}, {}, meta));
    }
    return out;
}
const values = await decode(occ, {occupancy:1, 0xf001:223, 0xf004:0, 0xf007:465, 0xf00b:45, 0xf00c:25, 0xf00d:7});
assert.deepEqual(values, {occupancy:true,target_distance:2.23,radar_sensitivity:0,maximum_range:4.65,
    fading_time:4.5,detection_delay:2.5,illuminance_age:7});
assert.equal((await decode('msIlluminanceMeasurement',{measuredValue:65535})).illuminance,null);
assert.equal((await decode('msIlluminanceMeasurement',{measuredValue:20001})).illuminance,100);
const byKey = key => d.toZigbee.find(t=>t.key.includes(key));
for (const [key, val, attr, raw] of [['maximum_range',4.65,0xf007,465],['fading_time',4.5,0xf00b,45],
    ['detection_delay',2.5,0xf00c,25]]) {
    await byKey(key).convertSet(endpoint,key,val,meta);
    assert.deepEqual(writes.at(-1), [occ,{[attr]:{value:raw,type:0x21}}]);
}
await byKey('illuminance_age').convertGet(endpoint,'illuminance_age',meta);
assert.deepEqual(reads.at(-1), [occ,[0xf00d]]);
await d.configure(device, {}, d);
const id = r => r.attribute?.ID ?? r.attribute;
assert.equal(reports.filter(r=>id(r)==='occupancy' && r.minimumReportInterval===0 && r.maximumReportInterval===600).length,1);
assert.equal(reports.filter(r=>id(r)==='measuredValue' && r.minimumReportInterval===60 &&
    r.maximumReportInterval===3600 && r.reportableChange===1000).length,1);
assert(!reports.some(r=>[0xf000,0xf001,0xf00d,0xf00f,0xf010,0xf011,0xf012,0xf013,0xf014].includes(id(r))));
assert.equal(writes.length, 3, 'configure must not issue attribute writes');
assert(!reads.some(([,attrs])=>attrs.includes(0xf010)), 'resume_radar is write-only');
assert.deepEqual(await decode(occ, {0xf00f:1, 0xf010:1, 0xf011:86401, 0xf012:5, 0xf013:0, 0xf014:0xffffffff}),
    {safe_mode:true, uptime:86401, boot_count:5, uart_connected:false, uart_errors:0xffffffff});
assert.deepEqual(await decode(occ, {0xf00f:0,0xf011:0,0xf012:1,0xf013:1,0xf014:0}),
    {safe_mode:false, uptime:0, boot_count:1, uart_connected:true, uart_errors:0});
for (const [key, attr] of [['safe_mode',0xf00f],['uptime',0xf011],['boot_count',0xf012],
    ['uart_connected',0xf013],['uart_errors',0xf014]]) {
    const expose = exp.find(e=>e.name===key);
    assert.equal(expose.access, 5);
    assert.equal(expose.category, 'diagnostic');
    assert.equal(byKey(key).convertSet, undefined);
    await byKey(key).convertGet(endpoint,key,meta);
    assert.deepEqual(reads.at(-1), [occ,[attr]]);
}
assert.equal(exp.find(e=>e.name==='uptime').unit, 's');
const command = exp.find(e=>e.name==='resume_radar');
assert.equal(command.type, 'enum');
assert.equal(command.access, 2);
assert.deepEqual(command.values, ['resume']);
const resume = byKey(command.name);
assert.equal(resume.convertGet, undefined);
const invoke = (target, value='resume') => resume.convertSet(target,command.name,value,meta);
for (const value of ['ON', 'off', true, 1, null]) await assert.rejects(invoke(endpoint,value), /only "resume"/);
await assert.rejects(invoke({ID:1}), /single sensor/);
await assert.rejects(invoke({ID:2,getDevice:()=>device}), /endpoint 1/);
assert.equal(writes.length, 3);
// Independent simulated devices exercise both real outcomes and a missing response.
await Promise.all([0,1,undefined].map(async mode => {
    const events = [];
    const target = new Endpoint();
    target.getDevice = () => device;
    target.write = async (...args) => events.push(['write',...args]);
    target.read = async (...args) => {
        events.push(['read',...args]);
        return mode === undefined ? {} : {0xf00f:mode};
    };
    const start = performance.now();
    if (mode === undefined) await assert.rejects(invoke(target), /confirm safe_mode/);
    else assert.deepEqual(await invoke(target), {state:{safe_mode:mode===1}});
    assert(performance.now()-start >= 1450);
    assert.deepEqual(events, [
        ['write',occ,{0xf010:{value:1,type:0x20}}],
        ['read',occ,[0xf00f]],
    ]);
}));
console.log('ZHC S_1: OK, exposes',names.length,'reporting configs',reports.length);
