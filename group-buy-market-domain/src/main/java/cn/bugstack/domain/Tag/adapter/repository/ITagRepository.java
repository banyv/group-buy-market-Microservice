package cn.bugstack.domain.Tag.adapter.repository;


// 代码导读：这个仓储接口定义领域层需要的数据能力，领域只依赖接口，不关心 MyBatis、Redis 或外部系统怎么实现。
import cn.bugstack.domain.Tag.model.entity.CrowdTagsJobEntity;

public interface ITagRepository {


    CrowdTagsJobEntity queryCrowdTagsJobEntity(String tagId, String batchId);

    void addCrowdTagUserId(String tagId, String userId);

    void updateCrowdTagsStatistics(String tagId, int size);
}
