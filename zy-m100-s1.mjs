// Zigbee2MQTT converter for the custom ZY-M100-S_1 firmware only.
import * as m from 'zigbee-herdsman-converters/lib/modernExtend';
import {access, presets} from 'zigbee-herdsman-converters/lib/exposes';

const OCC = 'msOccupancySensing';
const UINT8 = 0x20;
const UINT16 = 0x21;
const UINT32 = 0x23;
const INT16 = 0x29;
const SAFE_MODE = 0xf00f;
const RESUME = 0xf010;
const onChange = {min: 0, max: 0, change: 1};

// Until DP104 arrives, the sensor has no illuminance sample. A blind logarithmic
// conversion of the ZCL invalid marker 0xffff would produce millions of lux.
const light = m.illuminance({reporting: {min: 60, max: 3600, change: 1000}});
for (const converter of light.fromZigbee) {
    const convert = converter.convert;
    converter.convert = (model, msg, ...args) =>
        msg.data.measuredValue === 0xffff ? {illuminance: null} : convert(model, msg, ...args);
}

const definition = {
    zigbeeModel: ['ZY-M100-S1-ZRD'],
    model: 'ZY-M100-S1-ZRD',
    ota: true,
    vendor: 'Tuya',
    description: 'ZY-M100-S_1 presence sensor with custom firmware',
    exposes: [
        presets.enum('resume_radar', access.SET, ['resume'])
            .withDescription('Try to start the radar interface after a safe mode boot. Check safe_mode for the result.'),
    ],
    toZigbee: [{
        key: ['resume_radar'],
        convertSet: async (entity, key, value) => {
            if (value !== 'resume') throw new Error('resume_radar accepts only "resume"');
            if (entity.ID !== 1 || typeof entity.getDevice !== 'function') {
                throw new Error('resume_radar requires endpoint 1 on a single sensor');
            }
            // Only a manual request may start the UART. Never cache or echo the command.
            await entity.write(OCC, {[RESUME]: {value: 1, type: UINT8}});
            await new Promise(resolve => setTimeout(resolve, 1500));
            const result = await entity.read(OCC, [SAFE_MODE]);
            const mode = result?.[SAFE_MODE];
            if (mode !== 0 && mode !== 1) throw new Error('Could not confirm safe_mode after resume_radar');
            return {state: {safe_mode: mode === 1}};
        },
    }],
    extend: [
        m.occupancy({reportingConfig: {min: 0, max: 600, change: 0}}),
        light,
        m.numeric({
            name: 'illuminance_age',
            cluster: OCC,
            attribute: {ID: 0xf00d, type: UINT16},
            description: 'Age of the latest illuminance reading; 65535 means unknown, valid age saturates at 65534 seconds',
            unit: 's',
            access: 'STATE_GET',
            entityCategory: 'diagnostic',
        }),
        m.numeric({
            name: 'target_distance',
            cluster: OCC,
            attribute: {ID: 0xf001, type: UINT16},
            description: 'Distance to the target; reporting is disabled when distance_report_interval is 0',
            unit: 'm',
            scale: 100,
            precision: 2,
            access: 'STATE_GET',
        }),
        m.numeric({
            name: 'distance_report_interval',
            cluster: OCC,
            attribute: {ID: 0xf002, type: UINT16},
            description: 'Minimum interval between target distance reports; 0 disables reporting',
            unit: 's',
            valueMin: 0,
            valueMax: 3600,
            valueStep: 1,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'distance_deadband',
            cluster: OCC,
            attribute: {ID: 0xf003, type: UINT16},
            description: 'Minimum distance change required for a report',
            unit: 'cm',
            valueMin: 0,
            valueMax: 500,
            valueStep: 1,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'distance_offset',
            cluster: OCC,
            attribute: {ID: 0xf009, type: INT16},
            description: 'Distance calibration offset, added after scaling',
            unit: 'cm',
            valueMin: -300,
            valueMax: 300,
            valueStep: 1,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'distance_scale',
            cluster: OCC,
            attribute: {ID: 0xf00a, type: UINT16},
            description: 'Distance calibration multiplier, applied before the offset',
            unit: '%',
            valueMin: 50,
            valueMax: 200,
            valueStep: 1,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'radar_sensitivity',
            cluster: OCC,
            attribute: {ID: 0xf004, type: UINT8},
            description: 'Sensitivity of the radar',
            valueMin: 0,
            valueMax: 9,
            valueStep: 1,
            reporting: onChange,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'minimum_range',
            cluster: OCC,
            attribute: {ID: 0xf006, type: UINT16},
            description: 'Minimum detection range',
            unit: 'm',
            scale: 100,
            precision: 2,
            valueMin: 0,
            valueMax: 9.5,
            valueStep: 0.15,
            reporting: onChange,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'maximum_range',
            cluster: OCC,
            attribute: {ID: 0xf007, type: UINT16},
            description: 'Maximum detection range',
            unit: 'm',
            scale: 100,
            precision: 2,
            valueMin: 0,
            valueMax: 9.5,
            valueStep: 0.15,
            reporting: onChange,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'fading_time',
            cluster: OCC,
            attribute: {ID: 0xf00b, type: UINT16},
            description: 'Delay before clearing presence after the target disappears',
            unit: 's',
            scale: 10,
            precision: 1,
            valueMin: 0.5,
            valueMax: 1500,
            valueStep: 0.1,
            reporting: onChange,
            entityCategory: 'config',
        }),
        m.numeric({
            name: 'detection_delay',
            cluster: OCC,
            attribute: {ID: 0xf00c, type: UINT16},
            description: 'Delay before reporting presence',
            unit: 's',
            scale: 10,
            precision: 1,
            valueMin: 0,
            valueMax: 10,
            valueStep: 0.1,
            reporting: onChange,
            entityCategory: 'config',
        }),
        m.binary({
            name: 'safe_mode',
            cluster: OCC,
            attribute: {ID: SAFE_MODE, type: UINT8},
            valueOn: [true, 1],
            valueOff: [false, 0],
            description: 'Whether the firmware startup safety mode has disabled the radar interface',
            access: 'STATE_GET',
            entityCategory: 'diagnostic',
        }),
        m.numeric({
            name: 'uptime',
            cluster: OCC,
            attribute: {ID: 0xf011, type: UINT32},
            description: 'Time since the Zigbee module started',
            unit: 's',
            access: 'STATE_GET',
            entityCategory: 'diagnostic',
        }),
        m.numeric({
            name: 'boot_count',
            cluster: OCC,
            attribute: {ID: 0xf012, type: UINT8},
            description: 'Consecutive boot count at this startup, capped at 5',
            access: 'STATE_GET',
            entityCategory: 'diagnostic',
        }),
        m.binary({
            name: 'uart_connected',
            cluster: OCC,
            attribute: {ID: 0xf013, type: UINT8},
            valueOn: [true, 1],
            valueOff: [false, 0],
            description: 'The Zigbee module recognized the radar product ID and recently received valid UART frames',
            access: 'STATE_GET',
            entityCategory: 'diagnostic',
        }),
        m.numeric({
            name: 'uart_errors',
            cluster: OCC,
            attribute: {ID: 0xf014, type: UINT32},
            description: 'Sum of checksum failures, oversized frames and dropped UART receive bytes',
            access: 'STATE_GET',
            entityCategory: 'diagnostic',
        }),
    ],
};

export default definition;
