import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./e2e',workers:1,retries:0,timeout:60000,reporter:'list',use:{baseURL:'http://localhost:3400',headless:true,trace:'retain-on-failure'},outputDir:'test-results'});
