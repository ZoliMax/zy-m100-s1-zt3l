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
assert(!d.ota);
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
assert(!reports.some(r=>[0xf000,0xf001,0xf00d].includes(id(r))));
console.log('ZHC S_1: OK, exposes',names.length,'reporting configs',reports.length);
