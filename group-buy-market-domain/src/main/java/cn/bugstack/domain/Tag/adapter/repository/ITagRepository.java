package cn.bugstack.domain.Tag.adapter.repository;

import cn.bugstack.domain.Tag.model.entity.CrowdTagsJobEntity;

public interface ITagRepository {


    CrowdTagsJobEntity queryCrowdTagsJobEntity(String tagId, String batchId);

    void addCrowdTagUserId(String tagId, String userId);

    void updateCrowdTagsStatistics(String tagId, int size);
}
