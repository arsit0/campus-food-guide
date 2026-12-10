const nav = require('../../utils/helpers')
Component({
  properties: { post: Object, compact: Boolean },
  methods: { open() { nav.open('post', this.data.post.id) } }
})
