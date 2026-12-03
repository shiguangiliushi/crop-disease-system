"""启动文件：`ros2 launch crop_disease_ros detector.launch.py`

参数通过 launch 的 `param` 覆盖，例如：

    ros2 launch crop_disease_ros detector.launch.py \
        backend_url:=https://www.shiguangiliushi.com \
        backend_token:=<你的设备 Token>
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    share_dir = get_package_share_directory('crop_disease_ros')
    default_params = os.path.join(share_dir, 'config', 'detector.yaml')

    declared = [
        DeclareLaunchArgument('params_file', default_value=default_params,
                              description='参数文件路径'),
        DeclareLaunchArgument('image_topic', default_value='/camera/image_raw'),
        DeclareLaunchArgument('model_path', default_value='models/best.pt'),
        DeclareLaunchArgument('device', default_value='cpu'),
        DeclareLaunchArgument('max_fps', default_value='5.0'),
        DeclareLaunchArgument('backend_url', default_value=''),
        DeclareLaunchArgument('backend_token', default_value=''),
        DeclareLaunchArgument('upload_images', default_value='false'),
        DeclareLaunchArgument('crop_hint', default_value=''),
        DeclareLaunchArgument('source', default_value='robot'),
    ]

    node = Node(
        package='crop_disease_ros',
        executable='detector',
        name='crop_disease_detector',
        output='screen',
        parameters=[
            LaunchConfiguration('params_file'),
            {
                'image_topic': LaunchConfiguration('image_topic'),
                'model_path': LaunchConfiguration('model_path'),
                'device': LaunchConfiguration('device'),
                'max_fps': LaunchConfiguration('max_fps'),
                'backend_url': LaunchConfiguration('backend_url'),
                'backend_token': LaunchConfiguration('backend_token'),
                'upload_images': LaunchConfiguration('upload_images'),
                'crop_hint': LaunchConfiguration('crop_hint'),
                'source': LaunchConfiguration('source'),
            },
        ],
    )

    return LaunchDescription(declared + [node])