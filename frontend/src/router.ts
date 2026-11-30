import Vue from 'vue';
import Router from 'vue-router';

import GeneralMenu from './views/layout/GeneralMenu.vue';
import GeneralSidebar from './views/layout/GeneralSidebar.vue';
import Stub from './views/pages/stub/Stub.vue';

Vue.use(Router);

export default new Router({
  mode: 'history',
  routes: [
    {
      name: 'home',
      path: '/',
      components: {
        menu: GeneralMenu,
        sidebar: GeneralSidebar,
        page: () => import('./views/pages/home/Home.vue'),
      },
    },
    {
      name: 'error',
      path: '/error/:code',
      components: {
        menu: GeneralMenu,
        sidebar: GeneralSidebar,
        page: () => import('./views/pages/error/Error.vue'),
      },
    },

    {
      name: 'activate',
      path: '/activate/:token',
      components: {
        menu: GeneralMenu,
        sidebar: GeneralSidebar,
        page: () => import('./views/pages/activate/Activate.vue'),
      }
    },

    {
      name: 'about',
      path: '/about/:n?',
      components: { menu: GeneralMenu, page: Stub },
    },
    {
      name: 'rules',
      path: '/rules',
      components: {
        menu: GeneralMenu,
        sidebar: GeneralSidebar,
        page: () => import('./views/pages/rules/Rules.vue'),
      },
    },
    {
      name: 'donate',
      path: '/donate',
      components: {
        menu: GeneralMenu,
      },
    },
    {
      path: '/community',
      components: {
        menu: GeneralMenu,
        page: () => import('./views/pages/community/Community.vue'),
      },
      children: [{
        name: 'community',
        path: ':n?',
        component: () => import('./views/pages/community/UsersList.vue'),
      }],
    },
    {
      name: 'polls',
      path: '/polls/:n?',
      components: { menu: GeneralMenu, page: Stub },
    },
    {
      name: 'chat',
      path: '/fm',
      components: { menu: GeneralMenu, page: Stub },
    },
    {
      path: '/profile/:login',
      components: {
        menu: GeneralMenu,
        page: () => import('./views/pages/profile/Profile.vue'),
      },
      children: [{
        name: 'profile',
        path: '',
        component: () => import('./views/pages/profile/Information.vue'),
      }, {
        name: 'profile-games',
        path: 'games',
      }, {
        name: 'profile-characters',
        path: 'characters',
      }, {
        name: 'profile-settings',
        path: 'settings',
        component: () => import('./views/pages/profile/Settings.vue'),
      }],
    },

    {
      path: '/forum/:id',
      components: {
        menu: GeneralMenu,
        sidebar: GeneralSidebar,
        page: () => import('./views/pages/forum/Forum.vue'),
      },
      children: [{
        name: 'forum',
        path: ':n?',
        component: () => import('./views/pages/forum/TopicsList.vue'),
      }],
    },
    {
      path: '/topic/:id',
      components: {
        menu: GeneralMenu,
        sidebar: GeneralSidebar,
        page: () => import('./views/pages/topic/Topic.vue'),
      },
      children: [{
        name: 'topic',
        path: ':n?',
        component: () => import('./views/pages/topic/TopicComments.vue'),
      }],
    },
    ...['games', 'create-game', 'game', 'game-comments', 'create-character', 'game-characters', 'game-settings']
      .map(name => ({ name, path: `/${name}/:id?/:rest*`, components: { menu: GeneralMenu, page: Stub } })),
    {
      name: 'game-room',
      path: '/session/:id',
      components: { menu: GeneralMenu, page: Stub },
    },
  ],
});
