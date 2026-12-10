const service = require('../../services/food-service')
const storage = require('../../utils/storage')
const config = require('../../utils/config')
const nav = require('../../utils/helpers')

Page({
  data: {
    keyword: '', query: '', tag: '', category: '全部', categories: config.categories,
    history: [], hot: [], results: [], stores: [], searched: false, focus: false, demoNote: config.demoNote
  },
  onLoad(options) {
    const category = nav.safeDecode(options.category)
    const tag = nav.safeDecode(options.tag)
    const valid = config.categories.includes(category)
    this.setData({
      category: valid ? category : '全部', tag, focus: !valid && !tag,
      hot: service.getFoodList().slice(0, 5).map(food => food.name)
    })
    if (valid || tag) this.run('')
  },
  onShow() { this.setData({ history: storage.read('history') }) },
  input(event) {
    const keyword = event.detail.value
    this.setData({ keyword, focus: false })
    if (!keyword.trim() && this.data.query) this.run('')
  },
  submit(event) {
    this.run(event.detail.value === undefined ? this.data.keyword : event.detail.value, true)
  },
  useTerm(event) { this.run(event.currentTarget.dataset.term, true) },
  selectCategory(event) {
    this.setData({ category: event.currentTarget.dataset.value })
    this.run(this.data.keyword)
  },
  reset() {
    this.setData({ category: '全部', tag: '' })
    this.run('')
    this.setData({ focus: true })
  },
  clearHistory() {
    if (storage.clear('history')) this.setData({ history: [] })
  },
  run(value, remember = false) {
    const query = value.trim()
    const { category, tag } = this.data
    if (remember && query) storage.remember('history', query, 10)
    const searched = Boolean(query || tag || category !== '全部')
    this.setData({
      keyword: query, query, searched, focus: false, history: storage.read('history'),
      results: searched ? service.getFoodList({ keyword: query, category, tag }) : [],
      stores: query && category === '全部' && !tag ? service.searchStores(query) : []
    })
  },
  openStore(event) { nav.open('store', event.currentTarget.dataset.id) },
  open(event) { nav.detail(event.currentTarget.dataset.id) }
})
