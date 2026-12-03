"""作物病害识别 ROS 2 节点包。

只导出节点类，导入时不初始化任何 ROS 资源 —— 便于在没装 ROS 的机器上跑静态检查。
"""

from .detector_node import CropDiseaseDetector  # noqa: F401

__all__ = ['CropDiseaseDetector']
