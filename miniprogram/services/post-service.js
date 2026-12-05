const storage = require('../utils/storage')
const catalog = require('./food-service')
const media = require('./post-images')
const key = 'community-v2'
const author = { id: 'local-user', name: '校园食客', avatar: '/assets/icons/profile-on.svg' }
const topics = ['校园美食', '今日探店', '学生党推荐', '平价美食', '宝藏小店', '深夜食堂']
const limits = { title: 30, body: 1000, images: 9, topics: 3 }
const blank = () => ({ title: '', body: '', images: [], topics: [], storeId: '', dishId: '' })

function read() { return storage.read(key, null) || { posts: [], drafts: {}, favorites: [] } }

function collect(state) {
  return new Set([...state.posts, ...Object.values(state.drafts)].flatMap(item => item.images))
}

function commit(previous, next, silent) {
  if (!storage.write(key, next, !silent)) return false
  const kept = collect(next)
  const discarded = [...collect(previous)].filter(path => !kept.has(path))
  if (discarded.length) media.removeImages(discarded)
  return true
}

function getDraft(id = '') { return read().drafts[id || 'new'] || null }

function saveDraft(id, form, silent = false) {
  const current = read()
  return commit(current, { ...current, drafts: { ...current.drafts, [id || 'new']: form } }, silent)
}


function normalize(form) {
  const { images, topics: chosen } = form
  const storeId = String(form.storeId || '')
  const dishId = String(form.dishId || '')
  return { title: form.title.trim(), body: form.body.trim(), images, topics: chosen, storeId, dishId }
}

function publish(id, form) {
  const nextForm = normalize(form)
  if (!nextForm.title || !nextForm.body) return { error: '请填写标题和正文' }
  if (nextForm.title.length > limits.title || nextForm.body.length > limits.body) return { error: '标题或正文超出字数限制' }
  if (nextForm.images.length > limits.images || nextForm.topics.length > limits.topics) return { error: '图片或话题数量超出限制' }
  if (nextForm.images.length && media.missingImages(nextForm.images).length) return { error: '部分图片已失效，请移除后重新选图' }
  const store = nextForm.storeId && catalog.getStore(nextForm.storeId)
  const dish = nextForm.dishId && catalog.getFoodDetail(nextForm.dishId)
  if ((nextForm.storeId && !store) || (nextForm.dishId && (!dish || String(dish.storeId) !== nextForm.storeId))) {
    return { error: '关联门店或菜品已失效，请重新选择' }
  }
  const state = read()
  const previous = id && state.posts.find(post => post.id === id && post.userId === author.id)
  if (id && !previous) return { error: '这篇笔记已无法编辑' }
  const timestamp = Date.now()
  const post = { ...nextForm, id: id || 'note_' + timestamp + '_' + Math.random().toString(36).slice(2),
    userId: author.id, createdAt: previous ? previous.createdAt : timestamp, updatedAt: timestamp }
  const drafts = { ...state.drafts }
  delete drafts[id || 'new']
  const posts = previous ? state.posts.map(item => item.id === id ? post : item) : [post, ...state.posts]
  return commit(state, { ...state, posts, drafts }, true) ? { post } : { error: '保存失败，内容仍在编辑页，请重试' }
}

function decorate(post) {
  const time = new Date(post.createdAt)
  return { ...post, author, timeLabel: time.getFullYear() + '年' + (time.getMonth() + 1) + '月' + time.getDate() + '日',
    coverImage: post.images[0] || '', imageHeight: post.images.length > 1 ? 300 : post.images.length ? 244 : 0 }
}

function list({ storeId, favorite = false } = {}) {
  const state = read()
  return state.posts.filter(post => (!storeId || post.storeId === String(storeId)) &&
    (!favorite || state.favorites.includes(post.id))).map(decorate)
}

function get(id) {
  const item = read().posts.find(post => post.id === id)
  return item ? decorate(item) : null
}

function remove(id) {
  const state = read()
  if (!state.posts.some(post => post.id === id && post.userId === author.id)) return false
  const drafts = { ...state.drafts }
  delete drafts[id]
  return commit(state, { posts: state.posts.filter(post => post.id !== id), drafts,
    favorites: state.favorites.filter(value => value !== id) })
}

function isFavorite(id) { return read().favorites.includes(id) }

function toggleFavorite(id) {
  const state = read()
  const wasSaved = state.favorites.includes(id)
  if (!state.posts.some(post => post.id === id)) return wasSaved
  const favorites = wasSaved ? state.favorites.filter(value => value !== id) : [id, ...state.favorites]
  return commit(state, { ...state, favorites }) ? !wasSaved : wasSaved
}

module.exports = { author, topics, limits, blank, getDraft, saveDraft, publish, list, get, remove, isFavorite, toggleFavorite }
