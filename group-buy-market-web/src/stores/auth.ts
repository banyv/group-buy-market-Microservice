import { defineStore } from 'pinia'
import { getCookie, setCookie, deleteCookie } from '@/utils/cookie'

const LOGIN_COOKIE = 'loginToken'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    userId: getCookie(LOGIN_COOKIE),
  }),
  getters: {
    isLoggedIn: (state) => Boolean(state.userId),
  },
  actions: {
    setLoginToken(token: string) {
      setCookie(LOGIN_COOKIE, token, 30)
      this.userId = token
    },
    refreshFromCookie() {
      this.userId = getCookie(LOGIN_COOKIE)
    },
    logout() {
      deleteCookie(LOGIN_COOKIE)
      this.userId = null
    },
  },
})
