const posts = require('../../services/post-service')
const nav = require('../../utils/helpers')

Page({
  data: { items: [], draft: false },
  onShow() { this.setData({ items: posts.list(), draft: Boolean(posts.getDraft()) }) },
  compose() { nav.open('compose') }
})
