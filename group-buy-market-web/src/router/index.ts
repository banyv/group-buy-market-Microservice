import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import HomeView from '@/views/HomeView.vue'
import LoginView from '@/views/LoginView.vue'
import OrdersView from '@/views/OrdersView.vue'
import OpsAgentView from '@/views/OpsAgentView.vue'
import PayCallbackTestView from '@/views/PayCallbackTestView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { public: true },
    },
    {
      path: '/',
      name: 'home',
      component: HomeView,
    },
    {
      path: '/orders',
      name: 'orders',
      component: OrdersView,
    },
    {
      path: '/ops',
      name: 'ops-agent',
      component: OpsAgentView,
    },
    {
      path: '/pay-callback-test',
      name: 'pay-callback-test',
      component: PayCallbackTestView,
    },
  ],
})

router.beforeEach((to) => {
  const authStore = useAuthStore()
  authStore.refreshFromCookie()

  if (to.meta.public) {
    if (to.name === 'login' && authStore.isLoggedIn) {
      return { name: 'home' }
    }
    return true
  }

  if (!authStore.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  return true
})

export default router
