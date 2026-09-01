const eventIdInput = document.getElementById('eventId');
const scanButton = document.getElementById('scanButton');
const modeText = document.getElementById('modeText');
const statusText = document.getElementById('statusText');
const tagIdEl = document.getElementById('tagId');
const resultText = document.getElementById('resultText');
const logEl = document.getElementById('log');
const modeButtons = document.querySelectorAll('.mode-btn');

let currentMode = 'tag-in';
let ndefReader = null;

function addLog(message) {
  const line = document.createElement('p');
  line.textContent = `${new Date().toLocaleTimeString()} - ${message}`;
  logEl.prepend(line);
}

function updateMode(mode) {
  currentMode = mode;
  const modeLabel = mode === 'tag-in' ? 'Tag In' : 'Tag Out';
  modeText.textContent = modeLabel;
  resultText.textContent = `Mode set to ${modeLabel}`;

  modeButtons.forEach((button) => {
    button.classList.toggle('active', button.dataset.mode === mode);
  });
}

function extractTagValue(event) {
  const serialNumber = event.serialNumber || event?.message?.serialNumber;
  if (serialNumber) {
    return serialNumber;
  }

  const records = event.message?.records || [];
  for (const record of records) {
    if (record.recordType === 'text') {
      const decoder = new TextDecoder();
      const data = record.data ? decoder.decode(record.data) : '';
      if (data) return data;
    }

    if (record.recordType === 'url') {
      return 'URL record';
    }
  }

  return 'Tag read but no usable identifier returned';
}

async function startScan() {
  if (!('NDEFReader' in window)) {
    statusText.textContent = 'Unsupported';
    resultText.textContent = 'Web NFC is not supported on this browser/device.';
    addLog('Web NFC is not available in this browser. Use Chrome on Android with NFC enabled.');
    return;
  }

  try {
    statusText.textContent = 'Scanning...';
    resultText.textContent = `Waiting for ${currentMode === 'tag-in' ? 'tag in' : 'tag out'} event`;
    addLog(`Starting NFC scan in ${currentMode} mode.`);

    if (!ndefReader) {
      ndefReader = new NDEFReader();
    }

    await ndefReader.scan();

    ndefReader.onreading = (event) => {
      const tagValue = extractTagValue(event);
      tagIdEl.textContent = tagValue;
      statusText.textContent = 'Read successful';
      resultText.textContent = `${currentMode === 'tag-in' ? 'Tag In' : 'Tag Out'} recorded for ${eventIdInput.value}`;
      addLog(`Tag read: ${tagValue} | Event: ${eventIdInput.value} | Mode: ${currentMode}`);
    };

    ndefReader.onreadingerror = () => {
      statusText.textContent = 'Read error';
      resultText.textContent = 'Unable to read the NFC tag.';
      addLog('NFC read error encountered.');
    };
  } catch (error) {
    statusText.textContent = 'Error';
    resultText.textContent = error.message || 'Failed to start scanner.';
    addLog(`Scan start failed: ${error.message || error}`);
    console.error(error);
  }
}

modeButtons.forEach((button) => {
  button.addEventListener('click', () => updateMode(button.dataset.mode));
});

scanButton.addEventListener('click', startScan);
updateMode(currentMode);
