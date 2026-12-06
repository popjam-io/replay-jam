import { startReplay, type ReplayHandle } from './index'

declare global { interface Window { ReplayJam?: ReplayHandle } }

const script = document.currentScript as HTMLScriptElement | null
if (script && !window.ReplayJam) {
  const endpoint = script.dataset.endpoint || new URL(script.src).origin
  const projectKey = script.dataset.projectKey
  if (projectKey) {
    window.ReplayJam = startReplay({endpoint, projectKey,
      maskAllText: script.dataset.maskText !== 'false',
      maskAllInputs: true,
      blockSelector: script.dataset.blockSelector,
      onError: (error) => console.warn('[Replay Jam]', error.message),
    })
  } else console.warn('[Replay Jam] Add data-project-key to start recording.')
}
