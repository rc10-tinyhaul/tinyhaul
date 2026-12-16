from setuptools import setup

package_name = 'loading_lane'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml', 'README.md']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='rc10-tinyhaul',
    maintainer_email='noreply@example.com',
    description='Lane line detection from the Pinky front camera.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'lane_detector = loading_lane.node:main',
            'lane_follow = loading_lane.follow_node:main',
            'lane_score = loading_lane.score_node:main',
        ],
    },
)
