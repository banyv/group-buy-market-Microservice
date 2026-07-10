/**
 * 监听服务；在单体服务中，解耦流程。类似MQ的使用，如Spring的Event，Guava的事件总线都可以。如果使用了 Redis 那么也可以有发布/订阅使用。
 * Guava：https://bugstack.cn/md/road-map/guava.html
 */
package cn.bugstack.trigger.listener;
// 代码导读：这个包说明文件用于标记当前包的职责，正常不会放业务逻辑。
