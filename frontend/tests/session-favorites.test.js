import test from 'node:test'
import assert from 'node:assert/strict'
import { api } from '../src/api/backend.js'
import { chooseChatbot, loadSessions, setSessionFavorite, store } from '../src/store.js'

test('a slow sidebar read cannot undo a confirmed favorite', async () => {
  const original = { sidebarSessions: api.sidebarSessions, setSessionFavorite: api.setSessionFavorite }
  try {
    store.token = 'owner'
    store.chatbotId = 'ddi'
    store.sessions = [{ id: 'one', is_favorite: false, period: 'older' }]
    let resolveOld
    api.sidebarSessions = () => new Promise(r => { resolveOld = r })
    const stale = loadSessions()
    api.setSessionFavorite = async (id, bot, value) => {
      assert.deepEqual([id, bot, value], ['one', 'ddi', true])
      return { is_favorite: true }
    }
    api.sidebarSessions = async () => ({ items: [{ id: 'one', is_favorite: true, period: 'older' }], refresh_at: '2026-11-25T00:00:00+08:00' })
    assert.equal(await setSessionFavorite('one', true), true)
    resolveOld({ items: [{ id: 'one', is_favorite: false }] })
    await stale
    assert.equal(store.sessions[0].is_favorite, true)
    assert.equal(store.sessions[0].period, 'older')
  } finally { Object.assign(api, original) }
})

test('failed and late favorite writes preserve the visible session and release the button', async () => {
  const original = { sidebarSessions: api.sidebarSessions, setSessionFavorite: api.setSessionFavorite }
  try {
    store.token = 'owner'
    store.chatbots = [{ id: 'ddi' }, { id: 'xlsx' }]
    store.chatbotId = 'ddi'
    store.sessions = [{ id: 'one', is_favorite: false }]
    api.setSessionFavorite = async () => { throw new Error('offline') }
    await assert.rejects(setSessionFavorite('one', true), /offline/)
    assert.equal(store.sessions[0].is_favorite, false)
    assert.equal(store.favoritePending.one, undefined)
    let finish
    api.setSessionFavorite = () => new Promise(resolve => { finish = resolve })
    const late = setSessionFavorite('one', true)
    assert.equal(store.favoritePending.one, true)
    api.sidebarSessions = async () => ({ items: [{ id: 'two', period: 'today', is_favorite: false }] })
    await chooseChatbot('xlsx')
    finish({ is_favorite: true })
    assert.equal(await late, undefined)
    assert.deepEqual(store.sessions.map(s => s.id), ['two'])
  } finally { Object.assign(api, original) }
})
