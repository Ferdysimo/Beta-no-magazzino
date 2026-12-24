import { createWorker, OEM } from 'tesseract.js';

import { readDepositPhoto, recognizeWith } from './depositReceipt';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const OCR_ASSET_ROOT = `${process.env.PUBLIC_URL || ''}/tesseract`;

// Lettore gratuito che lavora nel browser: la foto non va a servizi esterni.
export const createDepositReader = () => {
  let ready = null;

  const getWorker = () => {
    if (!ready) {
      ready = createWorker('ita', OEM.LSTM_ONLY, {
        workerPath: `${OCR_ASSET_ROOT}/worker.min.js`,
        corePath: `${OCR_ASSET_ROOT}/core`,
        langPath: `${OCR_ASSET_ROOT}/lang`,
      });
      ready.catch(() => { ready = null; });
    }
    return ready;
  };

  return {
    read: async (url) => {
      const response = await fetch(`${BACKEND_URL}${url}`);
      if (!response.ok) throw new Error('Foto non disponibile');
      return readDepositPhoto(await response.blob(), recognizeWith(await getWorker()));
    },
    close: () => {
      ready?.then(worker => worker.terminate()).catch(() => {});
      ready = null;
    },
  };
};
