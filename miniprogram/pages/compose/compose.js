const posts = require('../../services/post-service')
const catalog = require('../../services/food-service')
const media = require('../../services/post-images')
const nav = require('../../utils/helpers')

const toast = title => wx.showToast({ title, icon: 'none' })
const indexOf = event => Number(event.currentTarget.dataset.index)

Page({
  data: {
    id: '', form: posts.blank(), limits: posts.limits, topics: posts.topics, chosen: {},
    store: null, dish: null, picker: '', query: '', options: [], selectedImage: 0,
    working: false, submitting: false, restored: false, error: '', publishedId: '', unavailable: false
  },
  onLoad(options) {
    const id = nav.safeDecode(options.id)
    const original = id ? posts.get(id) : null
    if (id && !original) { this.setData({ unavailable: true }); return }
    const draft = posts.getDraft(id)
    const form = { ...posts.blank() }
    const source = draft || original
    if (source) Object.keys(form).forEach(key => { form[key] = source[key] })
    this.setData({ id, restored: Boolean(draft) })
    this.paint(form)
    if (id) wx.setNavigationBarTitle({ title: '编辑笔记' })
  },
  onHide() { this.flush() },
  onUnload() { this.closed = true; this.flush() },
  paint(form, extra = {}) {
    this.setData({ form, store: form.storeId ? catalog.getStore(form.storeId) : null,
      dish: form.dishId ? catalog.getFoodDetail(form.dishId) : null,
      chosen: nav.favoriteLookup(form.topics), ...extra })
  },
  edit(patch, extra, immediate = false) {
    if (this.data.submitting || this.data.publishedId) return
    this.paint({ ...this.data.form, ...patch }, { error: '', ...extra })
    if (!this.dirty && wx.enableAlertBeforeUnload) {
      wx.enableAlertBeforeUnload({ message: '离开编辑页？内容会尝试保存为本机草稿。' })
    }
    this.dirty = true
    this.pending = true
    clearTimeout(this.timer)
    if (immediate) this.flush()
    else this.timer = setTimeout(() => this.flush(), 350)
  },
  flush() {
    clearTimeout(this.timer)
    if (!this.pending || this.data.publishedId) return true
    if (!posts.saveDraft(this.data.id, this.data.form, true)) return false
    this.pending = false
    return true
  },
  save() {
    if (this.data.working || this.data.submitting || this.data.publishedId) return
    this.pending = true
    if (!this.flush()) { this.setData({ error: '草稿保存失败，请检查存储后重试' }); return }
    this.disarm()
    toast('草稿已保存在本机')
  },
  disarm() {
    this.dirty = false
    this.pending = false
    clearTimeout(this.timer)
    if (wx.disableAlertBeforeUnload) wx.disableAlertBeforeUnload()
  },
  input(event) { this.edit({ [event.currentTarget.dataset.field]: event.detail.value }) },
  toggleTopic(event) {
    const topic = event.currentTarget.dataset.topic
    const chosen = this.data.form.topics
    if (!chosen.includes(topic) && chosen.length >= posts.limits.topics) { toast('最多选择 3 个话题'); return }
    this.edit({ topics: chosen.includes(topic) ? chosen.filter(value => value !== topic) : [...chosen, topic] })
  },
  async pickImages() {
    if (this.data.working || this.data.submitting || this.data.publishedId) return
    const count = posts.limits.images - this.data.form.images.length
    if (!count) return
    this.setData({ working: true, error: '' })
    try {
      const added = await media.pickImages(count)
      if (this.closed) { media.removeImages(added); return }
      if (added.length) {
        const images = [...this.data.form.images, ...added]
        this.edit({ images }, { selectedImage: images.length - added.length }, true)
        if (this.pending) this.setData({ error: '图片已选中，草稿暂未保存，请重试保存' })
      }
    } catch (error) {
      const message = error.message || error.errMsg || ''
      if (!this.closed && !/cancel/i.test(message)) this.setData({
        error: /auth|denied|permission/i.test(message) ? '相机或相册权限未开启，请检查微信权限后重试' :
          error.message || '选图失败，请重试'
      })
    } finally {
      if (!this.closed) this.setData({ working: false })
    }
  },
  selectImage(event) {
    const index = indexOf(event)
    this.setData({ selectedImage: index })
    media.preview(this.data.form.images, index)
  },
  deleteImage(event) {
    const images = this.data.form.images.filter((_, index) => index !== indexOf(event))
    this.edit({ images }, { selectedImage: Math.max(0, Math.min(this.data.selectedImage, images.length - 1)) }, true)
  },
  moveImage(event) {
    const images = [...this.data.form.images]
    const from = this.data.selectedImage
    const to = from + Number(event.currentTarget.dataset.step)
    if (to < 0 || to >= images.length) return
    ;[images[from], images[to]] = [images[to], images[from]]
    this.edit({ images }, { selectedImage: to }, true)
  },
  openPicker(event) {
    const kind = event.currentTarget.dataset.kind
    if (this.data.submitting || this.data.publishedId || (kind === 'dish' && !this.data.store)) return
    this.filter('', kind)
  },
  closePicker() { this.setData({ picker: '', query: '', options: [] }) },
  filterPicker(event) { this.filter(event.detail.value, this.data.picker) },
  filter(query, picker) {
    const options = picker === 'store' ? catalog.searchStores(query) :
      catalog.getStoreFoods(this.data.form.storeId).filter(item => item.name.includes(query.trim()))
    this.setData({ query, picker, options })
  },
  chooseLink(event) {
    const id = String(event.currentTarget.dataset.id || '')
    if (this.data.picker === 'store') {
      const changed = id !== this.data.form.storeId
      this.edit({ storeId: id, dishId: changed ? '' : this.data.form.dishId })
    } else {
      const dish = catalog.getFoodDetail(id)
      if (dish && String(dish.storeId) !== this.data.form.storeId) return
      this.edit({ dishId: dish ? dish.id : '' })
    }
    this.closePicker()
  },
  submit() {
    if (this.data.working || this.data.submitting) return
    if (this.data.publishedId) { this.openPublished(); return }
    this.setData({ submitting: true, error: '' })
    const { post, error } = posts.publish(this.data.id, this.data.form)
    if (error) { this.setData({ error, submitting: false }); return }
    this.setData({ publishedId: post.id })
    this.disarm()
    toast(this.data.id ? '修改已保存' : '已发布 · 仅本机可见')
    this.openPublished()
  },
  openPublished() {
    this.setData({ submitting: true })
    const callbacks = { fail: () => this.setData({ submitting: false, error: '笔记已保存，点「查看笔记」重试打开' }) }
    if (this.data.id) wx.navigateBack({ delta: 1, ...callbacks })
    else wx.redirectTo({ url: nav.route('post', this.data.publishedId), ...callbacks })
  }
})
