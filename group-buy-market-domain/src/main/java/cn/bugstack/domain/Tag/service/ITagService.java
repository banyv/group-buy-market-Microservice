package cn.bugstack.domain.Tag.service;


// 代码导读：这个接口定义人群标签写入能力，营销链路通过它维护可见人群数据。
public interface ITagService {

    void execTagBatchJob(String tagId,String batchId);



}
