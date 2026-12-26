/*
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/

export const pause = (ms: number): Promise<void> =>
  new Promise((resolve) => {
    setTimeout(resolve, ms)
  })

/** Resolves with the promise, or with undefined once `ms` has passed. */
export const within = <T>(promise: Promise<T>, ms: number): Promise<T | undefined> => {
  let timer: ReturnType<typeof setTimeout>
  const timeout = new Promise<undefined>((resolve) => {
    timer = setTimeout(() => resolve(undefined), ms)
  })
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer))
}

/** Resolves true once the worker is in one of `states`, false if it is thrown away. */
const reaches = (worker: ServiceWorker, states: ServiceWorkerState[]): Promise<boolean> =>
  new Promise((resolve) => {
    const check = () => {
      const reached = states.includes(worker.state)
      if (!reached && worker.state !== 'redundant') return
      worker.removeEventListener('statechange', check)
      resolve(reached)
    }
    worker.addEventListener('statechange', check)
    check()
  })

export const installs = (worker: ServiceWorker): Promise<boolean> =>
  reaches(worker, ['installed', 'activating', 'activated'])

export const activates = (worker: ServiceWorker): Promise<boolean> => reaches(worker, ['activated'])
