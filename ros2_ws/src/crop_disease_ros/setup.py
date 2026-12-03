from glob import glob

from setuptools import find_packages, setup

package_name = 'crop_disease_ros'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
    ],
    install_requires=['setuptools', 'requests', 'numpy'],
    zip_safe=True,
    maintainer='shiguangiliushi',
    maintainer_email='2053588053@qq.com',
    description='农作物叶片病害识别（ROS 2 节点）',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'detector = crop_disease_ros.detector_node:main',
        ],
    },
)