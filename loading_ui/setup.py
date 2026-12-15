from setuptools import setup

package_name = 'loading_ui'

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
    description='PyQt control panel for the loading station.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'loading_ui = loading_ui.main:main',
        ],
    },
)
